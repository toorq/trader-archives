import json,re,sys
sys.stdout.reconfigure(encoding='utf-8')
slug=sys.argv[1]
md=open(f'content/profiles/{slug}.md',encoding='utf-8').read()
d=json.load(open(f'data/{slug}/archive.json',encoding='utf-8'))
R=d['records']
P=r'[\s\u3000“”‘’\"\'（）()【】\[\]，。：；、！？,.:;!?/%\-\$\*\u2014\u2013~～]'
def n(s): return re.sub(P,'',s)
texts=[n(r.get('text') or '') for r in R]
body='\n'.join(l for l in md.split('\n') if not l.startswith('>'))
# 关键：先匹配全部引号对（允许任意长度），再按长度过滤。
# 若正则里写 {4,}，遇到 "女大" 这类短词会跳过起始引号，导致后续配对整体错位。
pairs=re.findall(r'"([^"\n]*)"', body)
seen=set(); bad=[]
for raw in pairs:
    q=n(raw)
    if len(q)<4 or q in seen: continue
    seen.add(q)
    if not any(q in t for t in texts): bad.append(raw)
print(f'行内引号 {len(seen)} 处，未命中 {len(bad)} 处')
for b in bad: print('  ✗', b)
