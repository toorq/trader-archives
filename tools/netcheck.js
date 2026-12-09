const http=require('http'),WebSocket=require('ws');
const PORT=9333;
const gj=(p,m='GET')=>new Promise((res,rej)=>{const r=http.request({host:'127.0.0.1',port:PORT,path:p,method:m},x=>{let b='';x.on('data',c=>b+=c);x.on('end',()=>{try{res(JSON.parse(b))}catch(e){rej(e)}})});r.on('error',rej);r.end()});
(async()=>{
  for(const path of ['/index.html','/thankucrypto/profile.html','/thankucrypto/system.html','/dotyyds1234/system.html','/aleabitoreddit/profile.html','/aleabitoreddit/system.html']){
    const t=await gj('/json/new?'+encodeURIComponent('http://127.0.0.1:8000/build'+path),'PUT');
    const ws=new WebSocket(t.webSocketDebuggerUrl,{perMessageDeflate:false});
    await new Promise(r=>ws.on('open',r));
    let id=0;const pend=new Map();const reqs=[];
    ws.on('message',m=>{const o=JSON.parse(m);
      if(o.id&&pend.has(o.id)){pend.get(o.id)(o);pend.delete(o.id)}
      if(o.method==='Network.requestWillBeSent')reqs.push(o.params.request.url);
    });
    const sd=(m,p={})=>new Promise(r=>{const i=++id;pend.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p}))});
    await sd('Network.enable');await sd('Page.enable');
    await sd('Page.navigate',{url:'http://127.0.0.1:8000/build'+path});
    await new Promise(r=>setTimeout(r,2200));
    const local=reqs.filter(u=>u.includes('127.0.0.1'));
    console.log(path,'→ 本地请求',local.length,'个');
    local.forEach(u=>console.log('    ',u.replace('http://127.0.0.1:8000','')));
    ws.close(); await gj('/json/close/'+t.id,'PUT').catch(()=>{});
  }
})();
