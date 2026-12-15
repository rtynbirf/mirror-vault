#!/usr/bin/env python3
"""Create full Git bundles, fetch Git LFS payloads, and capture enabled Wikis."""
import base64, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

TOKEN=os.environ["GH_TOKEN"]
ROOT=Path(os.environ.get("ACCOUNT_INVENTORY_OUT","account-snapshot"))
REPOS=json.loads((ROOT/"repositories.json").read_text(encoding="utf-8"))["repositories"]
REPORT={"schema_version":"1.0.0","repositories":[],"status":"PARTIAL"}

def run(cmd,env,cwd=None):
    p=subprocess.run(cmd,cwd=cwd,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError(f"{' '.join(cmd)} failed ({p.returncode}): {p.stderr[-3000:]}")
    return p.stdout

def main():
    auth=base64.b64encode(("x-access-token:"+TOKEN).encode()).decode()
    env=os.environ.copy()
    env["GIT_CONFIG_COUNT"]="1"
    env["GIT_CONFIG_KEY_0"]="http.https://github.com/.extraheader"
    env["GIT_CONFIG_VALUE_0"]="AUTHORIZATION: basic "+auth
    for repo in REPOS:
        full=repo["full_name"]; rid=str(repo["id"]); dest=ROOT/"repositories"/rid
        dest.mkdir(parents=True,exist_ok=True)
        item={"repository":full,"repository_id":rid,"git_bundle":"not_started","lfs":"not_started","wiki":"not_enabled"}
        try:
            with tempfile.TemporaryDirectory() as td:
                bare=Path(td)/"repo.git"
                run(["git","clone","--mirror",f"https://github.com/{full}.git",str(bare)],env)
                bundle=(dest/"repository.bundle").resolve()  # FIX: cwd=bare при bundle create — относительный путь рвётся (run 49611076516/49615220663: 91/91 FAILED)
                run(["git","bundle","create",str(bundle),"--all"],env,cwd=bare)
                run(["git","bundle","verify",str(bundle)],env)
                item["git_bundle"]="VERIFIED"
                item["bundle_bytes"]=bundle.stat().st_size
                item["refs"]=run(["git","for-each-ref","--format=%(refname)"],env,cwd=bare).splitlines()
                # Git LFS may not be installed; fail explicitly instead of treating pointers as payloads.
                lfs_check=subprocess.run(["git","lfs","version"],env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                if lfs_check.returncode:
                    item["lfs"]="UNAVAILABLE"
                    item["lfs_reason"]="git-lfs executable is not installed"
                else:
                    run(["git","lfs","fetch","--all"],env,cwd=bare)
                    src=bare/"lfs"/"objects"
                    if src.exists():
                        target=dest/"lfs"/"objects"
                        shutil.copytree(src,target,dirs_exist_ok=True)
                    item["lfs"]="FETCHED"
                if repo.get("has_wiki"):
                    wiki=Path(td)/"wiki.git"
                    try:
                        run(["git","clone","--mirror",f"https://github.com/{full}.wiki.git",str(wiki)],env)
                        wb=(dest/"wiki.bundle").resolve()  # FIX: тот же cwd=bare
                        run(["git","bundle","create",str(wb),"--all"],env,cwd=wiki)
                        run(["git","bundle","verify",str(wb)],env)
                        item["wiki"]="VERIFIED"
                    except Exception as e:
                        item["wiki"]="INACCESSIBLE"
                        item["wiki_reason"]=str(e)[-1500:]
                else:
                    item["wiki"]="NOT_ENABLED"
        except Exception as e:
            item["git_bundle"]="FAILED"; item["error"]=str(e)[-3000:]
        REPORT["repositories"].append(item)
    good=sum(1 for x in REPORT["repositories"] if x["git_bundle"]=="VERIFIED")
    lfsbad=sum(1 for x in REPORT["repositories"] if x["lfs"]!="FETCHED")
    wikibad=sum(1 for x in REPORT["repositories"] if x["wiki"]=="INACCESSIBLE")
    REPORT["summary"]={"repositories":len(REPORT["repositories"]),"git_bundles_verified":good,
                       "lfs_not_verified":lfsbad,"wiki_inaccessible":wikibad}
    REPORT["status"]="COMPLETE" if good==len(REPOS) and lfsbad==0 and wikibad==0 else "PARTIAL"
    (ROOT/"git-payload-report.json").write_text(json.dumps(REPORT,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({"summary":REPORT["summary"],"status":REPORT["status"]},indent=2))
    # A partial payload run is evidence, not a workflow pass for complete backup.
    return 0 if good==len(REPOS) else 1

if __name__=="__main__":
    try: raise SystemExit(main())
    except Exception as e:
        print(f"GIT_PAYLOAD_CAPTURE_FAILED: {e}",file=sys.stderr); raise SystemExit(1)
