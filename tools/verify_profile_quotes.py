import json,re,sys,os
sys.stdout.reconfigure(encoding='utf-8')
slug=sys.argv[1] if len(sys.argv)>1 else 'web3feng'
md=open(f'content/profiles/{slug}.md',encoding='utf-8').read()
d=json.load(open(f'data/{slug}/archive.json',encoding='utf-8'))
rows=d['records']
P=r'[\s\u3000“”‘’\"\'（）()【】\[\]，。：；、！？,.:;!?/%\-\$\*\u2014\u2013~～]'
def n(s): return re.sub(P,'',s)
texts=[n(r.get('text') or '') for r in rows]
quotes=[q for q in re.findall(r'^> (.+)$', md, re.M) if not q.startswith(('本文基于','归档说明'))]
bad=[]
for q in quotes:
    qq=re.sub(r'（(19|20)\d\d-\d\d-\d\d[^）]*）','',q)
    qq=re.sub(r'（♥[\d,]*）','',qq); qq=re.sub(r'（同上）','',qq)
    parts=[n(x) for x in re.split(r'……|\.{3,}', qq)]
    parts=[p for p in parts if len(p)>=6]
    if not parts: continue
    if not all(any(p in t for t in texts) for p in parts): bad.append(q)
print(f'引文 {len(quotes)} 条，未匹配 {len(bad)} 条')
for b in bad:
    print('---')
    print(b[:400])
    # 打印最长失败片段
    qq=re.sub(r'（(19|20)\d\d-\d\d-\d\d[^）]*）','',b)
    qq=re.sub(r'（♥[\d,]*）','',qq); qq=re.sub(r'（同上）','',qq)
    parts=[n(x) for x in re.split(r'……|\.{3,}', qq)]
    parts=[p for p in parts if len(p)>=6]
    for p in parts:
        if not any(p in t for t in texts):
            # 找最相近记录
            best=max(rows,key=lambda r: sum(1 for a,bb in zip(p,n(r.get('text') or '')) if a==bb))
            print('   FAIL片段:',p[:200])
            print('   最相似记录:',best['created_at'],(best.get('text') or '')[:300].replace('\n','⏎'))

# 日期+♥配对
dm={}
for r in rows:
    dm.setdefault((r['created_at'] or '')[:10],set()).add(r.get('likes'))
pairs=re.findall(r'（((?:19|20)\d\d-\d\d-\d\d)[，,]\s*♥([\d,]+)',md)
badp=[(d0,l) for d0,l in pairs if int(l.replace(',','')) not in dm.get(d0,set())]
print(f'\n日期♥配对 {len(pairs)} 处，未命中 {len(badp)} 处')
for d0,l in badp:
    print('  ',d0,'♥'+l,'实际:',dm.get(d0))
