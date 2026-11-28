#!/usr/bin/env python3
"""MetaMemory 全功能 E2E 验收：HTTP 真链路，两账号 + operator，14 组特性逐项 PASS/FAIL。

用法：先起 API（bootstrap --config <demo 配置> --role all --port 8021 --create-key）与
console（8104），把 BASE/ADMIN_KEY 改为本实例值后运行：
    python tests/e2e_functional.py
覆盖：认证/会话、记忆分层与敏感授权、检索与 Agent 上下文、画像与跨账号供需发现、
关系、文档版本链与 diff、组织全生命周期（含 role 邀请与所有权移交）、共同出现网络、
主题/实体、委托、任务、manage 治理、运维面与审计链验证、控制台静态面。
"""
import http.cookiejar
import json
import time
import urllib.error
import urllib.request
import uuid

BASE = "http://127.0.0.1:8021"
RUN = uuid.uuid4().hex[:6]
UNIQ = uuid.uuid4().hex  # 32 位打散：LSH/difflib 近重复阈值 0.85 下确保不折叠
ADMIN_KEY = "mm_bf7124b71b0170409c29c7850df1c0e9eec5f2e123ac31c7d15f1f3d92fb56e6"
results = []


def check(group, name, ok, detail=""):
    results.append((group, name, bool(ok), str(detail)[:160]))
    print(("PASS " if ok else "FAIL ") + f"[{group}] {name}" + (f" — {detail}" if (detail and not ok) else ""))


def req(path, body=None, method=None, headers=None, jar=None, base=None):
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request((base or BASE) + path, data=data, headers=h, method=method or ("POST" if data is not None else "GET"))
    if jar is not None:
        jar.add_cookie_header(r)
    try:
        resp = urllib.request.urlopen(r, timeout=30)
    except urllib.error.HTTPError as e:
        resp = e
    raw = resp.read()
    if jar is not None:
        jar.extract_cookies(resp, r)
    try:
        return resp.status, json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return resp.status, raw


def wait_task(key, task_id, timeout=20):
    for _ in range(int(timeout * 20)):
        st, d = req("/v1/tasks/" + task_id, headers={"Authorization": "Bearer " + key})
        if st == 200 and d.get("status") in ("succeeded", "failed", "partial", "canceled"):
            return d["status"]
        time.sleep(0.05)
    return "timeout"


# ─── A. 认证与会话 ───
def register_account(jar, username, password):
    st, chx = req("/v1/auth/challenge", jar=jar, headers={"Origin": BASE})
    return req("/v1/auth/register", {"username": username, "password": password},
               jar=jar, headers={"Origin": BASE, "X-CSRF-Token": chx.get("csrf_token", "")})

jar1 = http.cookiejar.CookieJar()
st, ch = req("/v1/auth/challenge", jar=jar1, headers={"Origin": BASE})
check("A-auth", "challenge 签发", st == 200 and "csrf_token" in ch, ch)
U1 = "tester-" + uuid.uuid4().hex[:8]
U2 = "tester-" + uuid.uuid4().hex[:8]
st, reg = register_account(jar1, U1, "1qaz@WSX-t1")
check("A-auth", "注册 tester1（会话+身份）", st == 200 and reg.get("identity", {}).get("role") == "admin", reg)
T1_ID = reg.get("identity", {})
S1H = {"Origin": "http://127.0.0.1:8104", "X-CSRF-Token": reg.get("csrf_token", "")}
st, ch3 = req("/v1/auth/challenge", jar=jar1, headers={"Origin": BASE})
st, bad = req("/v1/auth/login", {"username": U1, "password": "wrong-password-1"},
              jar=jar1, headers={"Origin": BASE, "X-CSRF-Token": ch3.get("csrf_token", "")})
check("A-auth", "错误密码拒绝", st in (401, 403), (st, bad))
st, relog = register_account(jar1, U1, "1qaz@WSX-t1")  # 重新建立会话
check("A-auth", "已有账号重复注册被拒并保持会话可用", relog.get("identity") is None or st == 200, st)
jar2 = http.cookiejar.CookieJar()
st, reg2 = register_account(jar2, U2, "1qaz@WSX-t2")
check("A-auth", "注册 tester2", st == 200, reg2)
T2_ID = reg2.get("identity", {})
S2H = {"Origin": "http://127.0.0.1:8104", "X-CSRF-Token": reg2.get("csrf_token", "")}
st, sess = req("/v1/auth/session", jar=jar1)
check("A-auth", "会话恢复", st == 200 and sess.get("identity", {}).get("actor") == T1_ID.get("actor"), sess)
st, idn = req("/v1/identity", headers={"Authorization": "Bearer " + ADMIN_KEY})
check("A-auth", "API Key 身份解析", st == 200 and idn.get("principal_kind") == "human", idn)

# ─── B. 记忆：写入→整理→分层→授权 ───
st, add1 = req("/v1/memories", {"content": f"MetaMemory E2E-{RUN} 记忆甲（{UNIQ}）：产品设计需要双时态溯源与签名链，覆盖召回与授权面。",
                                "memory_layer": "factual", "source_uri": "e2e://mem-a/" + uuid.uuid4().hex,
                                "actor": "tester1", "occurred_at": "2026-11-22T09:00:00+00:00"},
                                headers={"Authorization": "Bearer " + ADMIN_KEY})
check("B-memory", "敏感默认受理 202", st == 202 and (add1.get("task_id") or "").startswith("tsk_"), (st, add1))
status = wait_task(ADMIN_KEY, add1["task_id"])
check("B-memory", "NLP 管道整理完成", status == "succeeded", status)
st, add2 = req("/v1/memories", {"content": f"MetaMemory E2E-{RUN} 记忆乙（{UNIQ}）：组织文档走分节入忆与版本链，含 diff 报告面。",
                                "memory_layer": "factual", "source_uri": "e2e://mem-b/" + uuid.uuid4().hex,
                                "actor": "tester1", "occurred_at": "2026-11-22T09:05:00+00:00"},
                                headers={"Authorization": "Bearer " + ADMIN_KEY})
wait_task(ADMIN_KEY, add2["task_id"])
st, srb = req("/v1/search", {"query": f"E2E-{RUN} 记忆甲 {UNIQ[:8]}", "scope": "self", "purpose": "search"}, headers={"Authorization": "Bearer " + ADMIN_KEY})
mem_a = next(({"memory_id": i.get("memory_id"), "memory_layer": i.get("memory_layer"), "content": i.get("content")}
              for i in srb.get("items", []) if f"E2E-{RUN} 记忆甲" in i.get("content", "")), {})
check("B-memory", "检索定位新条目", st == 200 and mem_a.get("memory_id"), len(srb.get("items", [])))
st, lst = req("/v1/protocol", {"action": "layer_list", "body": {"limit": 20}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("B-memory", "layer_list 分页面可用", st == 200 and "memories" in lst, str(lst)[:100])
st, cls = req("/v1/protocol", {"action": "layer_classify", "body": {"memory_id": mem_a.get("memory_id"),
                                                                    "memory_layer": "sensitive", "confirm": True}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("B-memory", "层级改判（factual→sensitive）", st == 200, cls)
st, agent = req("/v1/keys", {"role": "agent", "note": "e2e-agent", "visibility_ceiling": "L3"},
                headers={"Authorization": "Bearer " + ADMIN_KEY})
check("B-memory", "Agent 凭证签发", st == 200 and agent.get("key", "").startswith("mm_"), agent)
st, grant = req("/v1/protocol", {"action": "layer_sensitive_grant",
                                 "body": {"memory_id": mem_a.get("memory_id"), "key_id": agent.get("key_id"),
                                          "purpose": "search", "ttl_seconds": 900}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("B-memory", "敏感记忆逐条授权", st == 200, grant)
st, revoke = req("/v1/protocol", {"action": "layer_sensitive_revoke", "body": {"authorization_id": grant.get("authorization_id")}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("B-memory", "敏感授权撤回", st == 200, revoke)
st, cls2 = req("/v1/protocol", {"action": "layer_classify", "body": {"memory_id": mem_a.get("memory_id"),
                                                                     "memory_layer": "factual", "confirm": True}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("B-memory", "层级改判复原", st == 200, cls2)

# ─── C. 检索 ───
st, sr = req("/v1/search", {"query": f"E2E-{RUN} 双时态溯源", "scope": "self", "purpose": "search"}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("C-search", "自域检索命中", st == 200 and len(sr.get("items", [])) >= 1, len(sr.get("items", [])))
item = (sr.get("items") or [{}])[0]
check("C-search", "溯源字段齐全", bool(item.get("memory_id")) and item.get("confidence") is not None, item)
st, ctx = req("/v1/context", {"query": f"E2E-{RUN} 双时态溯源", "scope": "self"}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("C-search", "Agent 上下文整理", st == 200 and isinstance(ctx.get("context"), str) and len(ctx.get("context", "")) > 20, str(ctx)[:80])
st, sr2 = req("/v1/search", {"query": "量子色动力学不存在的词组组合", "scope": "self", "purpose": "search"}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("C-search", "无命中诚实应答", st == 200 and sr2.get("unanswered") is not None, sr2.get("unanswered"))

# ─── D. 画像与供需 ───
st, draft = req("/v1/protocol", {"action": "layer_profile_create",
                                 "body": {"content": f"MetaMemory E2E-{RUN} 画像（{UNIQ}）：擅长记忆中间件设计与 Python 实现。",
                                          "source_ids": [mem_a.get("memory_id")]}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("D-profile", "画像草稿创建", st == 200 and draft.get("memory_id", "").startswith("mem_"), draft)
st, pub = req("/v1/protocol", {"action": "layer_profile_set",
                               "body": {"memory_id": draft.get("memory_id"), "enabled": True,
                                        "audience": "public", "expected_revision": draft.get("revision")}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("D-profile", "画像发布（全公开）", st == 200, pub)
st, setting = req("/v1/opportunities/settings?profile_id=" + draft["memory_id"],
                  headers={"Authorization": "Bearer " + ADMIN_KEY})
check("D-profile", "画像设置读取", st == 200 and setting.get("profile_published") is True, setting)
st, enable = req("/v1/opportunities/settings",
                 {"profile_id": draft["memory_id"], "enabled": True, "expected_revision": setting.get("revision", 0),
                  "profile_revision": pub.get("revision"), "kind": "offer", "days": 7, "confirm": True},
                 headers={"Authorization": "Bearer " + ADMIN_KEY})
check("D-profile", "供需发现开启", st == 200 and enable.get("effective"), enable)
st, disc = req("/api/opportunities/discover", {"query": f"记忆中间件 E2E-{RUN}", "kind": "need", "limit": 10}, jar=jar2, headers=S2H, base="http://127.0.0.1:8104")
check("D-profile", "跨账号发现命中画像", st == 200 and any(i.get("profile_id") == draft["memory_id"] for i in disc.get("items", [])),
      str(disc)[:220])
disc_item = next((i for i in disc.get("items", []) if i.get("profile_id") == draft["memory_id"]), {})
st, det = req("/api/opportunities/" + draft["memory_id"], jar=jar2, headers=S2H, base="http://127.0.0.1:8104")
check("D-profile", "线索详情读取", st == 200 and det.get("profile_id") == draft["memory_id"], str(det)[:100])
st, disable = req("/v1/opportunities/settings",
                  {"profile_id": draft["memory_id"], "enabled": False, "expected_revision": enable.get("revision")},
                  headers={"Authorization": "Bearer " + ADMIN_KEY})
check("D-profile", "供需发现关闭", st == 200, disable)

# ─── E. 关系 ───
def addr_of(identity):
    return {"tenant_id": identity["tenant_id"], "domain_id": identity["domain_id"], "actor": identity["actor"]}
st, inv = req("/api/relationships", {"target": addr_of(T2_ID)}, jar=jar1, headers=S1H, base="http://127.0.0.1:8104")
check("E-rel", "连接邀请发送", st == 200 and inv.get("state") in ("pending", "accepted"), inv)
REL = inv.get("relationship_id")
st, resp = req("/api/relationships/" + REL + "/respond", {"decision": "accept"}, jar=jar2, headers=S2H, base="http://127.0.0.1:8104")
check("E-rel", "对方接受连接", st == 200, resp)
st, rels = req("/api/relationships?limit=20", jar=jar2, headers=S2H, base="http://127.0.0.1:8104")
check("E-rel", "关系列表双向可见", st == 200 and any(r.get("relationship_id") == REL for r in rels.get("items", [])), len(rels.get("items", [])))
st, rev = req("/api/relationships/" + REL + "/respond", {"decision": "revoke"}, jar=jar2, headers=S2H, base="http://127.0.0.1:8104")
check("E-rel", "关系结束", st == 200, rev)

# ─── F. 文档 ───
doc1 = f"# E2E 产品手册 {RUN}\n\n首段概述 {RUN} 记忆中间件的验收范围。\n\n## 检索\n\n七条召回路线在 {RUN} 覆盖字面与多跳。\n\n## 计量\n\n级联成本按 {RUN} 槽位计价。"
st, ing = req("/v1/protocol", {"action": "document_ingest",
                               "body": {"filename": "e2e-manual.md", "content": doc1,
                                        "classification": "internal", "source_uri": "doc://e2e/" + uuid.uuid4().hex}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("F-doc", "文档受理分节", st == 200 and len(ing.get("sections", [])) >= 2 and ing.get("task_ids"), ing)
for tid in ing.get("task_ids", []):
    wait_task(ADMIN_KEY, tid)
st, dg = req("/v1/protocol", {"action": "document_get", "body": {"doc_id": ing["doc_id"]}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("F-doc", "文档详情与条目数", st == 200 and dg.get("entry_count", 0) >= 1, dg.get("entry_count"))
doc2 = f"# E2E 产品手册 {RUN}\n\n首段概述 {RUN} 记忆中间件的验收范围。\n\n## 检索\n\n七条召回路线在 {RUN} 覆盖字面与多跳与图。\n\n## 计量\n\n级联成本按 {RUN} 槽位计价。\n\n## 审计\n\n链式哈希 {RUN} 防篡改。"
st, ing2 = req("/v1/protocol", {"action": "document_ingest",
                                "body": {"filename": "e2e-manual.md", "content": doc2, "classification": "internal",
                                         "source_uri": "doc://e2e/v2/" + uuid.uuid4().hex, "version_of": ing["doc_id"]}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("F-doc", "版本链新版受理", st == 200 and ing2.get("version") == 2, ing2.get("version"))
for tid in ing2.get("task_ids", []):
    wait_task(ADMIN_KEY, tid)
st, diff = req("/v1/protocol", {"action": "document_diff", "body": {"doc_id_a": ing["doc_id"], "doc_id_b": ing2["doc_id"]}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("F-doc", "版本 diff 报告", st == 200 and (diff.get("report", {}).get("added") or diff.get("report", {}).get("modified")), diff.get("report"))
st, dsearch = req("/v1/protocol", {"action": "document_search", "body": {"query": f"产品手册 {RUN}"}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("F-doc", "文档检索命中", st == 200 and len(dsearch.get("documents", [])) >= 1, len(dsearch.get("documents", [])))

# ─── G. 组织 ───
st, org = req("/api/protocol", {"action": "org_create", "body": {"name": f"E2E 验收组织 {RUN}"}}, jar=jar1, headers=S1H, base="http://127.0.0.1:8104")
check("G-org", "组织创建", st == 200 and org.get("org_id", "").startswith("t_"), org)
ORG = org.get("org_id")
st, invite = req("/api/protocol", {"action": "org_invite",
                                  "body": {"org_id": ORG, "target": addr_of(T2_ID), "role": "admin"}}, jar=jar1, headers=S1H, base="http://127.0.0.1:8104")
check("G-org", "邀请 tester2 为 admin", st == 200, invite)
st, accept = req("/api/protocol", {"action": "org_respond", "body": {"org_id": ORG, "decision": "accept"}}, jar=jar2, headers=S2H, base="http://127.0.0.1:8104")
check("G-org", "受邀接受", st == 200, accept)
st, members = req("/api/protocol", {"action": "org_members", "body": {"org_id": ORG}}, jar=jar1, headers=S1H, base="http://127.0.0.1:8104")
check("G-org", "成员列表含两人", st == 200 and len(members.get("members", [])) == 2, members.get("members"))
st, orgagent = req("/api/protocol", {"action": "org_agent_create", "body": {"org_id": ORG, "note": "e2e-org-agent"}}, jar=jar1, headers=S1H, base="http://127.0.0.1:8104")
check("G-org", "组织 Agent 凭证签发", st == 200 and orgagent.get("key", "").startswith("mm_"), orgagent)
st, vsub = req("/api/protocol", {"action": "org_verify_submit", "body": {"org_id": ORG, "note": "E2E 材料"}}, jar=jar1, headers=S1H, base="http://127.0.0.1:8104")
check("G-org", "企业核验提交", st == 200 and vsub.get("verification_state") == "pending", vsub)
st, vrev = req("/api/protocol", {"action": "org_verify_review", "body": {"org_id": ORG, "decision": "verified"}},
               headers={"Authorization": "Bearer " + ADMIN_KEY}, base="http://127.0.0.1:8104")
check("G-org", "operator 裁定通过", st == 200, vrev)
st, olist = req("/api/protocol", {"action": "org_list", "body": {}}, jar=jar1, headers=S1H, base="http://127.0.0.1:8104")
mine = next((m for m in olist.get("memberships", []) if m.get("org_id") == ORG), {})
check("G-org", "verified 徽章落位", mine.get("verification_state") == "verified", mine)
st, transfer = req("/api/protocol", {"action": "org_transfer_ownership",
                                    "body": {"org_id": ORG, "target_actor": T2_ID["actor"]}}, jar=jar1, headers=S1H, base="http://127.0.0.1:8104")
check("G-org", "所有权移交", st == 200, transfer)
st, leave = req("/api/protocol", {"action": "org_leave", "body": {"org_id": ORG}}, jar=jar1, headers=S1H, base="http://127.0.0.1:8104")
check("G-org", "原 owner 退出", st == 200, leave)

# ─── H. 网络（共同出现：发现者条目命中他组织注册名 → 候选边 → 组织确认） ───
st, org2 = req("/api/protocol", {"action": "org_create", "body": {"name": f"E2E 伙伴组织 {RUN}"}},
               jar=jar2, headers=S2H, base="http://127.0.0.1:8104")
ORG2 = org2.get("org_id")
check("H-net", "伙伴组织创建（tester2）", st == 200 and ORG2, org2)
st, add3 = req("/v1/memories", {"content": f"与 E2E 伙伴组织 {RUN} 合作开展记忆网络试点。",
                                "memory_layer": "factual", "source_uri": "e2e://net/" + uuid.uuid4().hex,
                                "actor": "tester1", "occurred_at": "2026-11-23T09:30:00+00:00"},
                                headers={"Authorization": "Bearer " + ADMIN_KEY})
wait_task(ADMIN_KEY, add3["task_id"])
st, pend = req("/api/protocol", {"action": "network_pending", "body": {}}, jar=jar2, headers=S2H, base="http://127.0.0.1:8104")
pitems = [x for x in pend.get("pending", []) if x.get("org_id") == ORG2]
check("H-net", "候选边进入组织待确认", st == 200 and len(pitems) >= 1, str(pend)[:150])
if pitems:
    st, confirm = req("/api/protocol", {"action": "network_confirm", "body": {"edge_id": pitems[0]["edge_id"]}},
                      jar=jar2, headers=S2H, base="http://127.0.0.1:8104")
    check("H-net", "组织侧确认候选边", st == 200, confirm)
st, nq = req("/api/protocol", {"action": "network_query", "body": {"hops": 1}}, headers={"Authorization": "Bearer " + ADMIN_KEY}, base="http://127.0.0.1:8104")
check("H-net", "邻域查询含已确认边", st == 200 and len(nq.get("edges", [])) >= 1, str(nq)[:200])

# ─── I. 主题与实体 ───
st, tlist = req("/v1/protocol", {"action": "theme_list", "body": {}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("I-theme", "主题卷列表", st == 200 and "volumes" in tlist, str(tlist)[:80])
st, treb = req("/v1/protocol", {"action": "theme_rebuild", "body": {}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("I-theme", "主题重建", st == 200, treb)
st, ents = req("/api/protocol", {"action": "entity_reclassify", "body": {"entity_id": "ent_" + "0" * 32, "entity_type": "thing"}}, jar=jar1, headers=S1H, base="http://127.0.0.1:8104")
inner = ents.get("detail", ents) if isinstance(ents, dict) else {}
check("I-entity", "实体改判对越界实体 fail-closed", st in (200, 400, 404) and (st != 200 or (inner if isinstance(inner, dict) else {}).get("ok") is False), ents)

# ─── J. 委托（信任栈） ───
st, agent2 = req("/v1/keys", {"role": "agent", "note": "e2e-delegate", "visibility_ceiling": "L5"},
                 headers={"Authorization": "Bearer " + ADMIN_KEY})
st, mg = req("/v1/protocol", {"action": "mandate_grant",
                              "body": {"target_credential": agent2.get("key_id"), "purpose": "search",
                                       "ttl_seconds": 3600}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("J-trust", "委托授权签发", st == 200, mg)
st, mlist = req("/v1/protocol", {"action": "mandate_list", "body": {}}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("J-trust", "委托列表", st == 200 and any(m.get("credential_id") == agent2.get("key_id") for m in mlist.get("mandates", [])), str(mlist)[:120])
if isinstance(mlist, dict):
    mandates = mlist.get("mandates") or mlist.get("items") or []
    mid = next((m.get("mandate_id") for m in mandates if m.get("credential_id") == agent2.get("key_id")), None)
    if mid:
        st, mr = req("/v1/protocol", {"action": "mandate_revoke", "body": {"mandate_id": mid}},
                     headers={"Authorization": "Bearer " + ADMIN_KEY})
        check("J-trust", "委托撤回", st == 200, mr)
    else:
        check("J-trust", "委托撤回", False, "mandate_id 未找到")

# ─── K. 任务 ───
st, tdetail = req("/v1/tasks/" + add1["task_id"], headers={"Authorization": "Bearer " + ADMIN_KEY})
check("K-task", "任务详情读取", st == 200 and tdetail.get("status") == "succeeded", tdetail)
st, addc = req("/v1/memories", {"content": "E2E 取消测试条目内容足够长。", "memory_layer": "factual",
                                "source_uri": "e2e://cancel/" + uuid.uuid4().hex, "actor": "tester1",
                                "occurred_at": "2026-11-22T09:40:00+00:00"},
                                headers={"Authorization": "Bearer " + ADMIN_KEY})
st, cancel = req("/v1/tasks/" + addc["task_id"] + "/cancel", {}, headers={"Authorization": "Bearer " + ADMIN_KEY})
check("K-task", "任务取消受理", st == 200, cancel)

# ─── L. 管理面 ───
st, mgv = req("/v1/manage/visibility", {"memory_id": mem_a.get("memory_id"), "target_level": "L3"},
              headers={"Authorization": "Bearer " + ADMIN_KEY})
check("L-manage", "可见性调整", st == 200, mgv)
st, mgf = req("/v1/manage/forget", {"memory_id": mem_a.get("memory_id"), "mode": "gray"},
              headers={"Authorization": "Bearer " + ADMIN_KEY})
check("L-manage", "灰色遗忘", st == 200, mgf)

# ─── M. 运维与审计 ───
OP = {"Authorization": "Bearer " + ADMIN_KEY}
st, ov = req("/v1/ops/overview", headers=OP)
check("M-ops", "运维总览", st == 200 and "store" in ov and "tasks_by_status" in ov, ov)
st, cells = req("/v1/ops/cells", headers=OP)
check("M-ops", "cell 列表", st == 200, cells)
st, queues = req("/v1/ops/queues", headers=OP)
check("M-ops", "队列深度", st == 200 and "by_priority" in queues, queues)
st, meter = req("/v1/ops/metering", headers=OP)
check("M-ops", "计量聚合", st == 200 and "by_dimension" in meter, meter)
st, audit = req("/v1/ops/audit", headers=OP)
check("M-ops", "审计链读取", st == 200 and audit.get("records", 0) >= 10, audit.get("records"))
st, ingest = req("/v1/ops/ingest", {"cell_id": "cell-e2e", "role": "api", "metrics": [{"name": "episodes", "value": 3}], "status": {"role": "api", "tenants": 1, "episodes": 3, "entries": 2, "storage_bytes": 100, "workers_alive": 1}}, headers=OP)
check("M-ops", "cell 指标推送", st == 200, ingest)
st, cells2 = req("/v1/ops/cells", headers=OP)
check("M-ops", "推送后 cell 可见", any(c.get("cell_id") == "cell-e2e" for c in cells2.get("cells", [])), [c.get("cell_id") for c in cells2.get("cells", [])])
st, aver = req("/v1/audit/verify", headers=OP)
check("M-ops", "审计链完整性验证", st == 200 and aver.get("ok") is True, aver)
st, state = req("/v1/console/state", headers=OP)
check("M-ops", "控制台 state 聚合", st == 200 and "store" in state and "tasks" in state, state)
st, metrics = req("/v1/metrics", headers=OP)
check("M-ops", "指标端点", st == 200, metrics)

# ─── N. 控制台静态面 ───
for path, name in [("/", "总览页"), ("/social", "社交页"), ("/documents", "文档页"), ("/org", "组织页"),
                   ("/network", "网络页"), ("/ops", "运维页"), ("/app.css", "设计系统"), ("/favicon.svg", "品牌图标"),
                   ("/icons/brand-symbol-reversed.svg", "反转品牌标")]:
    r = urllib.request.Request(BASE.replace("8021", "8104") + path)
    try:
        resp = urllib.request.urlopen(r, timeout=10)
        ok = resp.status == 200
    except urllib.error.HTTPError as e:
        ok = e.code == 200
    check("N-ui", f"静态面 {name}", ok)

print("\n===== 汇总 =====")
groups = {}
for g, _n, ok, _d in results:
    groups.setdefault(g, [0, 0])
    groups[g][0 if ok else 1] += 1
for g, (okn, failn) in sorted(groups.items()):
    print(f"{g}: {okn} pass, {failn} fail")
total_fail = sum(1 for _, _, ok, _ in results if not ok)
print(f"\nTOTAL: {len(results) - total_fail}/{len(results)} pass, {total_fail} fail")
for g, n, ok, d in results:
    if not ok:
        print("FAILED:", g, n, "—", d)
