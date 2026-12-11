/* Catalogs for local portraits and linked film posters. */
(function(){
 let root;try{root=new URL('.',document.baseURI);}catch(_){root=new URL('https://oscars.kired.media/');}const actors=window.__ACTOR_MEDIA_INDEX__||{},films=window.__FILM_MEDIA_INDEX__||{};
 const load=(path,obj)=>fetch(new URL(path,root)).then(r=>r.ok?r.json():{}).then(d=>Object.assign(obj,d)).catch(()=>{});
 const ready=Promise.all([window.__ACTOR_MEDIA_INDEX__?null:load('media/catalog/actors.json',actors),window.__FILM_MEDIA_INDEX__?null:load('media/catalog/films.json',films)]);
 const localMedia = path => typeof path === 'string' && /^media\/catalog\/people\/[\w.-]+\.(?:jpg|jpeg|png|webp)$/i.test(path);
 function watchImage(image, placeholder = image, source) {
   if (source === undefined && image.complete) return;
   placeholder.classList.add('media-loading');
   const settled = () => {
     placeholder.classList.remove('media-loading');
     image.removeEventListener('load', settled);
     image.removeEventListener('error', settled);
   };
   image.addEventListener('load', settled);
   image.addEventListener('error', settled);
   if (source !== undefined) image.src = source;
 }
 function show(box,item){
   if(!box.isConnected||box.querySelector('img'))return;
   const sources=[localMedia(item?.local)?new URL(item.local,root).href:null,/^https:\/\//i.test(item?.url||'')?item.url:null].filter(Boolean);
   if(!sources.length)return;
   const img=new Image();img.alt='';img.loading='lazy';img.decoding='async';img.referrerPolicy='no-referrer';
   img.title=[item.author,item.license,item.source].filter(Boolean).join(' · ');
   function next(){const source=sources.shift();if(!source){img.remove();return;}watchImage(img,box,source);img.addEventListener('error',next,{once:true});}
   box.append(img);next();
 }
 const obs='IntersectionObserver'in window?new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting){obs.unobserve(e.target);ready.then(()=>show(e.target,actors[e.target.dataset.actorMedia]));}}),{rootMargin:'100px'}):null;
 window.ActorMedia={ready,watchImage,index:id=>actors[id],film:id=>films[id],observe(box,id,hasLocal){if(hasLocal)return;box.dataset.actorMedia=id;if(obs)obs.observe(box);else ready.then(()=>show(box,actors[id]));}};
})();
