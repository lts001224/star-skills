"""Offline gap analysis for verified Star reports. Never starts a target."""
import argparse
import html
import json
import re
import shutil
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

sys.path.insert(0,str(Path(__file__).resolve().parent))
import design
from knowledge import normalize

def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))

def save(p,x):
    p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding="utf8")

def require(condition,message):
    if not condition:raise ValueError(message)

def snapshot(root):
    k=root/"knowledge"
    meta=read(root/"analysis.json")
    stats=read(k/"summary.json")
    data=read(root/"qa/reports/summary.json")
    require(meta["status"]==data["status"] in ("passed","failed") and meta["phase"]=="complete","No completed test run")
    require(meta["result"]["run_id"]==data["run_id"] and meta["commit"]==stats["commit"],"Run or version mismatch")
    tests=data["tests"]
    junit=ET.parse(root/"qa/reports/junit.xml")
    counts=dict(passed=0,failed=0,errors=0,skipped=0)
    for case in junit.iter("testcase"):
        key=next((k for tag,k in [("error","errors"),("failure","failed"),("skipped","skipped")] if case.find(tag) is not None),"passed")
        counts[key]+=1
    require(tests["total"]==sum(counts.values())>0 and all(tests[key]==v for key,v in counts.items()),"JUnit counts disagree")
    require(meta["result"]["tests"]==tests and data["status"]!="passed" or (meta["result"]["tests"]==tests and tests["passed"]>0 and not tests["errors"] and not tests["failed"]),"Invalid result")
    sources={}
    for item in read(k/"api_inventory.json"):
        if item["eligible"]:
            sources.setdefault(item["route"],[]).append(dict(file=item["file"],line=item["line"],handler=item["owner"]+"."+item["method"]))
    scope=set(sources)
    measured=set(read(root/"qa/routes.json"))
    routes=data["routes"]
    absent=set(routes["missing"])
    require(scope and scope<=measured and absent<=measured and len(measured)==routes["declared"] and len(measured-absent)==routes["called"],"Incomplete measurement")
    missed=scope&absent
    require(stats["eligible"]==len(scope) and stats["called"]==len(scope-missed) and set(read(k/"gaps.json")["uncalled"])==missed,"Scope mismatch")
    rules=read(k/"test_matrix.json")
    require(len({r["id"] for r in rules})==len(rules)==stats["rules"] and sum(r["status"]=="关联用例通过" for r in rules)==stats["passed"],"Rule counts disagree")
    return dict(repository=meta["repository"],commit=meta["commit"],run=data["run_id"],tests=counts,scope=scope,hits=scope-missed,sources=sources,rules=rules)

def metrics(s):
    return dict(repository=s["repository"],commit=s["commit"],run=s["run"],tests=s["tests"],called=len(s["hits"]),eligible=len(s["scope"]),percent=round(100*len(s["hits"])/len(s["scope"]),2),rules=len(s["rules"]),verified=sum(r["status"]=="关联用例通过" for r in s["rules"]))

def compare(old,new):
    require(old["repository"]==new["repository"],"Different repositories")
    require(old["run"]!=new["run"],"Same run cannot be its own baseline")
    common=old["scope"] & new["scope"]
    previous=old["hits"]&common
    current=new["hits"]&common
    return dict(before=metrics(old),after=metrics(new),common=len(common),
        percentage_points=round((len(current)-len(previous))*100/len(common),2) if common else None,
        gained=sorted(current-previous),lost=sorted(previous-current),
        added=sorted(new["scope"]-common),removed=sorted(old["scope"]-common))

def risk(route):
    method,path=route.lower().split(" ",1)
    if re.search(r"order|pay|refund|stock|settle|checkout|transfer|invoice|balance",path):return "P0","涉及订单、结算、资金或库存"
    if re.search(r"login|logout|register|user|profile|address|role|auth|permission",path):return "P1","账号、个人数据或权限流程"
    if method!="get" or re.search(r"cart|goods|favorite|product",path):return "P1","业务操作或核心商品流程"
    return "P2","其余查询或页面"

def plan(s):
    rows=[]
    for route in sorted(s["scope"]-s["hits"]):
        priority,reason=risk(route)
        rows.append(dict(kind="route",key=route,priority=priority,reason=reason,sources=s["sources"][route]))
    for r in s["rules"]:
        if r["status"]!="关联用例通过":
            rows.append(dict(kind="rule",key=r["id"],priority="P0" if r["status"] in ("失败","常量冲突") else "P1",reason=r["status"],description=r["description"],sources=r["evidence"]))
    return sorted(rows,key=lambda x:(x["priority"],x["kind"],x["key"]))
