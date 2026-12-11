(async()=>{
  const list=document.getElementById('catalog-credits');if(!list)return;
  let cache={};
  try{const r=await fetch('../media/catalog/actors.json');if(r.ok)Object.assign(cache,await r.json());}catch(_){}
  try{const r=await fetch('../media/catalog/films.json');if(r.ok)Object.assign(cache,await r.json());}catch(_){}
  for(const [id,v] of Object.entries(cache).sort((a,b)=>a[0].localeCompare(b[0]))){
    if(!v.source||v.provider==="tmdb"||!(id.startsWith("tt") ? v.url||v.local : v.local))continue;
    const li=document.createElement('li'),a=document.createElement('a');
    if(!/^https:\/\/(commons\.wikimedia\.org|www\.themoviedb\.org)\//i.test(v.source))continue;
    a.href=v.source;a.textContent=v.file||id;li.append(a,document.createTextNode(` · ${id} · ${v.author||'Автор указан в источнике'} · ${v.license||''}`));
    if(/^https:\/\//.test(v.licenseURL||'')){const l=document.createElement('a');l.href=v.licenseURL;l.textContent='Условия лицензии';li.append(document.createTextNode(' · '),l);}
    list.append(li);
  }
  if(!list.children.length){const li=document.createElement('li');li.textContent='Локальный каталог дополнительных изображений пока пуст.';list.append(li);}
})();
