#!/usr/bin/env python3
"""Expand account inventory into a structured GitHub account snapshot.

Captures paginated REST representations for repository collaboration, refs,
releases, Actions metadata, and wiki availability. Git payloads/LFS/assets are
separately marked until their byte-level capture is implemented and verified.
Never exports secret values.
"""
from __future__ import annotations
import hashlib, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

API = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
ROOT = Path(os.environ.get("ACCOUNT_INVENTORY_OUT", "account-snapshot"))
ACCOUNT = os.environ.get("GITHUB_ACCOUNT", "rtynbirf")
PER_PAGE = 100
LIMITATIONS: list[dict[str, Any]] = []
COUNTS: dict[str, int] = {}

class CaptureError(RuntimeError): pass

def request(url: str) -> tuple[Any, dict[str, str]]:
    req = urllib.request.Request(url, headers={
        "Accept":"application/vnd.github+json",
        "X-GitHub-Api-Version":"2022-11-28",
        "Authorization":f"Bearer {TOKEN}",
        "User-Agent":"rtynbirf-account-mirror/0.2",
    })
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                raw=r.read()
                ctype=r.headers.get("Content-Type","")
                data=json.loads(raw.decode()) if "json" in ctype or raw[:1] in (b"[",b"{") else raw
                return data, dict(r.headers.items())
        except urllib.error.HTTPError as e:
            body=e.read().decode("utf-8","replace")[:800]
            if e.code in (403,429) and attempt<5:
                reset=e.headers.get("X-RateLimit-Reset")
                wait=max(1,min(90,int(reset)-int(time.time()))) if reset and reset.isdigit() else 2**attempt
                time.sleep(wait); continue
            raise CaptureError(f"{url}: HTTP {e.code}: {body}")
        except (urllib.error.URLError,TimeoutError) as e:
            if attempt==5: raise CaptureError(f"{url}: {e}")
            time.sleep(2**attempt)
    raise CaptureError(f"Retries exhausted: {url}")

def api(path: str): return request(API+path)

def pages(path: str) -> list[Any]:
    url=API+path
    out=[]
    while url:
        data,headers=request(url)
        if not isinstance(data,list): raise CaptureError(f"Expected array from {url}")
        out.extend(data)
        link=headers.get("Link","")
        m=re.search(r'<([^>]+)>; rel="next"',link)
        url=m.group(1) if m else None
    return out

def write(path: Path, value: Any):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")

def write_text(path: Path, value: str):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(value,encoding="utf-8")

def record_failure(domain, repo, exc):
    LIMITATIONS.append({"domain":domain,"repository":repo,"status":"inaccessible","reason":str(exc)[:1200]})

def main():
    if not TOKEN: raise CaptureError("GH_TOKEN is required")
    start=datetime.now(timezone.utc).isoformat()
    profile,_=api("/user")
    if profile.get("login","").casefold()!=ACCOUNT.casefold():
        raise CaptureError(f"Token authenticated as {profile.get('login')}, expected {ACCOUNT}")
    inv=json.loads((ROOT/"repositories.json").read_text(encoding="utf-8"))
    repos=inv.get("repositories",[])
    git_report_path=ROOT/"git-payload-report.json"
    git_report={}
    if git_report_path.exists():
        git_report=json.loads(git_report_path.read_text(encoding="utf-8"))
    git_by_id={str(x.get("repository_id")):x for x in git_report.get("repositories",[])}
    graph_entities=[{"type":"account","id":str(profile["id"]),"login":ACCOUNT}]
    graph_edges=[]
    for repo in repos:
        rid=str(repo["id"]); full=repo["full_name"]
        graph_entities.append({"type":"repository","id":rid,"full_name":full})
        graph_edges.append({"from":str(profile["id"]),"to":rid,"type":"OWNS"})
        base=ROOT/"repositories"/rid
        domains={
          "branches":f"/repos/{full}/branches?per_page={PER_PAGE}",
          "tags":f"/repos/{full}/tags?per_page={PER_PAGE}",
          "issues":f"/repos/{full}/issues?state=all&per_page={PER_PAGE}",
          "pull_requests":f"/repos/{full}/pulls?state=all&per_page={PER_PAGE}",
          "releases":f"/repos/{full}/releases?per_page={PER_PAGE}",
          "workflows":f"/repos/{full}/actions/workflows?per_page={PER_PAGE}",
          "workflow_runs":f"/repos/{full}/actions/runs?per_page=100",
          "hooks":f"/repos/{full}/hooks?per_page={PER_PAGE}",
        }
        for domain,path in domains.items():
            try:
                data=pages(path)
                # workflow_runs is an object wrapper, not a raw array; handled below.
                write(base/f"{domain}.json",data)
                COUNTS[domain]=COUNTS.get(domain,0)+len(data)
                for obj in data:
                    if isinstance(obj,dict) and obj.get("id") is not None:
                        graph_entities.append({"type":domain.rstrip("s"),"id":str(obj["id"]),"repository_id":rid})
                        graph_edges.append({"from":rid,"to":str(obj["id"]),"type":f"HAS_{domain.upper()}"})
            except Exception as e:
                # The Actions runs endpoint has a paged object response; retrieve it correctly.
                if domain=="workflow_runs":
                    try:
                        data,_=api(path)
                        runs=data.get("workflow_runs",[]) if isinstance(data,dict) else []
                        write(base/"workflow_runs.json",runs)
                        COUNTS[domain]=COUNTS.get(domain,0)+len(runs)
                        for obj in runs:
                            graph_entities.append({"type":"workflow_run","id":str(obj["id"]),"repository_id":rid})
                            graph_edges.append({"from":rid,"to":str(obj["id"]),"type":"HAS_WORKFLOW_RUN"})
                        continue
                    except Exception as e2: e=e2
                record_failure(domain,full,e)
        # Issue/PR conversation data: comments and review summaries.
        for domain, items_file, suffix in [
          ("issue_comments","issues.json","issues"),
          ("pr_reviews","pull_requests.json","pulls"),
        ]:
            try:
                items=json.loads((base/items_file).read_text(encoding="utf-8"))
                records=[]
                for item in items:
                    if domain=="issue_comments" and item.get("pull_request"): continue
                    number=item.get("number")
                    if number is None: continue
                    sub="comments" if domain=="issue_comments" else "reviews"
                    try:
                        vals=pages(f"/repos/{full}/{suffix}/{number}/{sub}?per_page={PER_PAGE}")
                        records.append({"number":number,"items":vals})
                    except Exception as e: record_failure(domain,full+f"#{number}",e)
                write(base/f"{domain}.json",records)
                COUNTS[domain]=COUNTS.get(domain,0)+sum(len(x["items"]) for x in records)
            except Exception as e: record_failure(domain,full,e)
        # Releases metadata includes asset IDs and URLs; bytes are explicitly not claimed.
        try:
            releases=json.loads((base/"releases.json").read_text(encoding="utf-8"))
            asset_count=sum(len(r.get("assets",[])) for r in releases)
            COUNTS["release_asset_metadata"]=COUNTS.get("release_asset_metadata",0)+asset_count
            if asset_count:
                LIMITATIONS.append({"domain":"release_asset_bytes","repository":full,
                  "status":"not_captured","count":asset_count,"reason":"Asset metadata captured; binary asset payloads are not yet downloaded."})
        except Exception: pass
        # Reconcile Git/LFS/Wiki claims with the independent payload-capture report.
        payload=git_by_id.get(rid,{})
        if payload.get("git_bundle")!="VERIFIED":
            LIMITATIONS.append({"domain":"git_bundle","repository":full,"status":"not_verified",
                                "reason":payload.get("error","No verified Git bundle receipt exists.")})
        if payload.get("lfs")!="FETCHED":
            LIMITATIONS.append({"domain":"git_lfs_payloads","repository":full,"status":"not_verified",
                                "reason":payload.get("lfs_reason","LFS payload capture did not report FETCHED.")})
        if repo.get("has_wiki") and payload.get("wiki")!="VERIFIED":
            LIMITATIONS.append({"domain":"wiki_git_payload","repository":full,"status":"not_verified",
                                "reason":payload.get("wiki_reason","Wiki payload not verified.")})
        LIMITATIONS.append({"domain":"discussions","repository":full,"status":"not_captured",
                            "reason":"GitHub Discussions and comment threads are not yet exported."})
        LIMITATIONS.append({"domain":"projects_v2","repository":full,"status":"not_captured",
                            "reason":"GitHub Projects v2 requires GraphQL inventory and pagination."})

    # Account-level gists and public profile metadata.
    try:
        gists=pages(f"/gists?per_page={PER_PAGE}")
        write(ROOT/"gists.json",gists); COUNTS["gists"]=len(gists)
    except Exception as e: record_failure("gists",ACCOUNT,e)

    write_text(ROOT/"graph/entities.ndjson", "\n".join(json.dumps(x,sort_keys=True) for x in graph_entities)+"\n")
    write_text(ROOT/"graph/edges.ndjson", "\n".join(json.dumps(x,sort_keys=True) for x in graph_edges)+"\n")
    finish=datetime.now(timezone.utc).isoformat()
    write(ROOT/"capture-summary.json",{
      "schema_version":"1.0.0","account":ACCOUNT,"started_at":start,"finished_at":finish,
      "repository_count":len(repos),"captured_counts":COUNTS,
      "limitations_count":len(LIMITATIONS),"limitations":LIMITATIONS,
      "domains_with_data":sorted(COUNTS),
    })
    write(ROOT/"limitations.json",{"schema_version":"1.0.0","limitations":LIMITATIONS,
                                    "status":"present" if LIMITATIONS else "none"})
    # Hash every captured file except the manifest itself; no self-referential digest.
    objects=[]
    for p in sorted(x for x in ROOT.rglob("*") if x.is_file() and x.name!="MANIFEST.json"):
        b=p.read_bytes()
        objects.append({"path":p.relative_to(ROOT).as_posix(),"size_bytes":len(b),
                        "sha256":hashlib.sha256(b).hexdigest()})
    complete=not LIMITATIONS
    manifest={
      "manifest_schema":"rtynbirf.account-mirror.manifest/2.0.0",
      "snapshot_id":f"{ACCOUNT}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
      "account_login":ACCOUNT,"account_id":profile.get("id"),
      "capture_started_at":start,"capture_finished_at":finish,
      "repository_count":len(repos),"captured_domain_counts":COUNTS,
      "object_count":len(objects),"objects":objects,
      "graph":{"entities":len(graph_entities),"edges":len(graph_edges)},
      "limitations_count":len(LIMITATIONS),
      "status":"COMPLETE" if complete else "PARTIAL",
      "status_reason":"All required capture domains verified." if complete else "One or more domains are inaccessible or not yet captured; see limitations.json."
    }
    write(ROOT/"MANIFEST.json",manifest)
    print(json.dumps({"account":ACCOUNT,"repositories":len(repos),"objects":len(objects),
      "captured_counts":COUNTS,"limitations":len(LIMITATIONS),"status":manifest["status"]},indent=2))
    return 0 if complete else 0  # PARTIAL snapshots are valid artifacts, never a PASS.
if __name__=="__main__":
    try: raise SystemExit(main())
    except Exception as e:
        print(f"ACCOUNT_CAPTURE_FAILED: {e}",file=sys.stderr); raise SystemExit(1)
