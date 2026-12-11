/* Editorial motion: real credited relationships, staged reveal (not an algorithm trace). */
(function(){
  'use strict';
  const NS='http://www.w3.org/2000/svg';
  const clamp=(n,a=0,b=1)=>Math.max(a,Math.min(b,n));
  const ease=t=>1-Math.pow(1-clamp(t),3);
  const mix=(a,b,t)=>a+(b-a)*t;
  const S=(tag,attrs={},text)=>{const n=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);if(text!==undefined)n.textContent=text;return n;};
  let raf=0;
  window.cancelCinema=()=>{cancelAnimationFrame(raf);raf=0;};
  window.cinematicRoute=function(root,route,from,to,graph,name,initials,portraits,mediaURL,colorURL,searches,actorSources){
    window.cancelCinema();root.replaceChildren();
    const mobile=matchMedia('(max-width:720px)').matches, W=mobile?390:1040,H=mobile?470:480;
    root.setAttribute('viewBox',`0 0 ${W} ${H}`);
    const gold='#c8b17a', paper='#f7f7f7', mid=H*.49;
    const people=[from,...route.map(m=>m.to)], count=people.length;
    const used=new Set(people), usedFilms=new Set(route.map(m=>m.film));
    const nodes=[], edges=[];const idMap=new Map();
    const defs=S('defs');root.append(defs);
    const gradient=S('radialGradient',{id:'cinema-halo'});gradient.append(S('stop',{offset:'0%', 'stop-color':gold,'stop-opacity':'.19'}),S('stop',{offset:'100%','stop-color':gold,'stop-opacity':'0'}));defs.append(gradient);
    const shimmer=S('linearGradient',{id:'cinema-shimmer-gradient'});
    shimmer.append(S('stop',{offset:'0%','stop-color':gold,'stop-opacity':0}),S('stop',{offset:'50%','stop-color':gold,'stop-opacity':'.32'}),S('stop',{offset:'100%','stop-color':gold,'stop-opacity':0}));
    defs.append(shimmer);
    const bg=S('g',{'aria-hidden':'true'}), faint=S('g'), pathLayer=S('g'), nodeLayer=S('g');root.append(bg,faint,pathLayer,nodeLayer);
    // Two roots on the same axis. Spatial arrangement is illustrative, not a metric.
    for(const x of [W*.12,W*.88]){bg.append(S('circle',{cx:x,cy:mid,r:mobile?85:155,fill:'url(#cinema-halo)'}));for(const r of [45,85,125]){if(mobile&&r>85)continue;bg.append(S('circle',{cx:x,cy:mid,r,fill:'none',stroke:'#c8b17a','stroke-opacity':'.075','stroke-dasharray':'2 6'}));}}
    const margin=mobile?46:86;
    const finalX=i=>margin+(W-2*margin)*i/Math.max(1,count-1);
    const addNode=(actor,x,y,delay,main,index=-1)=>{const n={actor,x,y,delay,main,index,depth:0};nodes.push(n);if(main)idMap.set(index,n);return n;};
    for(let i=0;i<count;i++){
      const x=finalX(i), endpoint=i===0||i===count-1;
      const y=endpoint?mid:mid+(i%2===0?1:-1)*Math.min(mobile?92:105,(count<=3?60:92));
      const n=addNode(people[i],x,y,endpoint?0:520+Math.min(i,count-1-i)*180,true,i); n.fx=x;n.fy=mid;
    }
    function addEdge(a,b,f,delay,main=false,idx=-1){edges.push({a,b,f,delay,main,idx});}
    for(let i=0;i<route.length;i++)addEdge(idMap.get(i),idMap.get(i+1),route[i].film,0,true,i);
    // Explore actual neighbors of the endpoints, then one more layer. A compact, bounded sample.
    const branchLimit=mobile?18:38;
    function candidateLinks(actor){const out=[];for(const f of graph.actors[actor].films){if(usedFilms.has(f))continue;for(const peer of graph.films[f].cast){if(peer!==actor&&!used.has(peer)){out.push({f,peer});break;}}}return out;}
    function grow(parent,limit,depth,side){
      let made=0;const list=candidateLinks(parent.actor);
      // Evenly sample the filmography instead of concentrating on the earliest releases.
      const order=[];for(let j=0;j<list.length;j++){let idx=(j%2===0?Math.floor(j/2):list.length-1-Math.floor(j/2));order.push(list[idx]);}
      for(const {f,peer} of order){if(used.has(peer)||usedFilms.has(f)||nodes.length-count>=branchLimit)continue;
        let angle=(side===0?0:Math.PI)+(made%2===0?1:-1)*(.36+Math.floor(made/2)*.62+depth*.12);
        if(depth>1)angle=(parent.y<mid?-1:1)*(.95+made*.4)+(side===0?0:.45);
        const radius=depth===1?(mobile?74:125)+(made%3)*18:(mobile?55:82);
        let x=clamp(parent.x+Math.cos(angle)*radius,22,W-22),y=clamp(parent.y+Math.sin(angle)*radius,30,H-35);
        // Bounded collision relaxation in layout space.
        for(let k=0;k<8;k++){let hit=nodes.find(n=>Math.hypot(n.x-x,n.y-y)<(n.main?30:20));if(!hit)break;angle+=.51;x=clamp(parent.x+Math.cos(angle)*radius,20,W-20);y=clamp(parent.y+Math.sin(angle)*radius,26,H-26);}
        if(nodes.some(n=>Math.hypot(n.x-x,n.y-y)<16))continue;
        const delay=depth===1?150+made*100:650+made*90+(parent.delay%250);
        const n=addNode(peer,x,y,delay,false);n.depth=depth;n.side=side;
        used.add(peer);usedFilms.add(f);addEdge(parent,n,f,delay);if(++made>=limit)break;
      }
    }
    grow(idMap.get(0),mobile?5:8,1,0);grow(idMap.get(count-1),mobile?5:8,1,1);
    for(const n of nodes.filter(n=>!n.main).slice(0,mobile?7:14))grow(n,mobile?1:2,2,n.side);
    // Add a few authentic cross-links within visible neighborhoods. Every edge refers to a real title.
    let cross=0;
    for(const n of nodes.filter(n=>!n.main)){
      if(cross>=(mobile?6:14))break;
      for(const f of graph.actors[n.actor].films){if(usedFilms.has(f))continue;const other=nodes.find(v=>v!==n&&graph.films[f].cast.includes(v.actor)&&Math.hypot(n.x-v.x,n.y-v.y)>28);if(!other)continue;addEdge(n,other,f,850+cross*18);usedFilms.add(f);cross++;break;}
    }
    const curve=(a,b,offset=0)=>{const dx=b.x-a.x,dy=b.y-a.y,len=Math.hypot(dx,dy)||1;return `M${a.x},${a.y} Q${(a.x+b.x)/2-dy/len*offset},${(a.y+b.y)/2+dx/len*offset} ${b.x},${b.y}`;};
    for(const e of edges){
      const layer=e.main?pathLayer:faint;
      const g=S('g',{'data-film':graph.films[e.f].id,'data-from':graph.actors[e.a.actor].id,'data-to':graph.actors[e.b.actor].id});layer.append(g);
      const title=S('title',{},`${name(e.a.actor)} — ${graph.films[e.f].localTitle||graph.films[e.f].title} — ${name(e.b.actor)}`);g.append(title);
      if(e.main){e.glow=S('path',{fill:'none',stroke:gold,'stroke-width':12,'stroke-opacity':'.08','stroke-linecap':'round'});g.append(e.glow);}
      e.line=S('path',{fill:'none',stroke:e.main?gold:'#a9a292','stroke-width':e.main?2.3:0.9,'stroke-linecap':'round',pathLength:1});g.append(e.line);
      e.pulse=S('circle',{r:e.main?4:2.1,fill:e.main?'#fff4d6':gold});g.append(e.pulse);
      if(e.main){e.film=S('rect',{width:mobile?8:12,height:mobile?12:18,rx:1,fill:gold,stroke:'#111','stroke-width':1});g.append(e.film);e.year=S('text',{'text-anchor':'middle',fill:gold,'font-size':mobile?12:15,'font-family':'Oswald local, Oswald, sans-serif'},String(graph.films[e.f].year));g.append(e.year);}
      e.g=g;g.setAttribute('opacity','0');
    }
    const knownPortrait=n=>portraits[graph.actors[n.actor].id];
    for(const [j,n] of nodes.entries()){
      const endpoint=n.main&&(n.index===0||n.index===count-1), radius=endpoint?(mobile?33:55):n.main?(mobile?Math.min(22,150/count):Math.min(38,245/count)):3.2;
      n.radius=radius;const g=S('g',{'data-actor':graph.actors[n.actor].id});nodeLayer.append(g);n.g=g;
      g.append(S('title',{},name(n.actor)));
      if(n.main){g.append(S('circle',{r:radius+5,fill:'none',stroke:gold,'stroke-opacity':'.28','stroke-width':1}));}
      g.append(S('circle',{r:radius,fill:n.main?'#20201e':'#8c8677',stroke:n.main?gold:'none','stroke-width':endpoint?2:1}));
      if(n.main){
        const t=S('text',{fill:paper,'text-anchor':'middle','dominant-baseline':'central','font-size':endpoint?(mobile?15:19):10,'font-family':'Golos local, Golos Text, sans-serif'},initials(name(n.actor)));g.append(t);
        const portrait=knownPortrait(n);
        const sources=actorSources?actorSources(n.actor):[portrait&&mediaURL(portrait)].filter(Boolean);
        if(sources.length){
          const clipId=`cinema-portrait-${j}`;
          const clip=S('clipPath',{id:clipId});
          clip.append(S('circle',{r:radius-1.6}));defs.append(clip);
          const edge=radius-1.6, clipPath=`url(#${clipId})`;
          const sheen=S('g',{'clip-path':clipPath});
          sheen.append(S('rect',{class:'cinema-shimmer',x:-edge,y:-edge,width:2*edge,height:2*edge,fill:'url(#cinema-shimmer-gradient)'}));
          const im=S('image',{x:-edge,y:-edge,width:2*edge,height:2*edge,'clip-path':clipPath,preserveAspectRatio:'xMidYMin slice'});
          im.addEventListener('load',()=>sheen.remove(),{once:true});
          function next(){const url=sources.shift();if(url){im.setAttribute('href',url);}else{im.remove();sheen.remove();}}
          im.addEventListener('error',next);
          g.append(sheen,im);
          next();
        }
        if(endpoint||(!mobile&&count<8)){const label=S('text',{y:radius+25,'text-anchor':'middle',fill:paper,'font-size':mobile?12:15,'font-family':'Golos local, Golos Text, sans-serif'},name(n.actor).split(' ').at(-1));g.append(label);}
      }
      g.setAttribute('opacity','0');
    }
    const first=searches<=1, speed=first?1.12:.9, duration=Math.round(3650*speed), start=performance.now();
    // Establish → explore → join → resolve. Secondary marks fade, path actors align.
    function draw(now){
      const t=(now-start)/speed;
      const settle=ease((t-2500)/700),fade=ease((t-2050)/650);
      for(const n of nodes){
        const visible=ease((t-n.delay)/350);
        const x=n.main?mix(n.x,n.fx,settle):n.x, y=n.main?mix(n.y,n.fy,settle):n.y;
        n.cx=x;n.cy=y;
        const appear=n.main?(n.index===0||n.index===count-1?visible:visible*ease((t-650)/500)):visible*(1-fade*.93);
        n.g.setAttribute('transform',`translate(${x} ${y}) scale(${mix(.45,1,visible)})`);n.g.setAttribute('opacity',appear);
      }
      for(const e of edges){
        const a={x:e.a.cx,y:e.a.cy},b={x:e.b.cx,y:e.b.cy};
        const off=(e.main?32:17)*(e.main?1-settle:1)*((e.idx%2||e.a.y>mid)?-1:1);
        const d=curve(a,b,off);e.line.setAttribute('d',d);if(e.glow)e.glow.setAttribute('d',d);
        // Route segments emerge from the two ends and meet; no claim that this is BFS trace.
        const rank=e.main?Math.min(e.idx,route.length-1-e.idx):0;
        const routeDelay=1250+rank*480/Math.max(1,Math.floor(route.length/2));
        const progress=ease((t-(e.main?routeDelay:e.delay))/520);
        e.g.setAttribute('opacity',e.main?progress:progress*(1-fade)*.65);
        e.line.setAttribute('stroke-dasharray','1');e.line.setAttribute('stroke-dashoffset',1-progress);
        if(e.main&&e.idx>=route.length/2){e.line.setAttribute('stroke-dashoffset',progress-1);}
        let q=0;
        if(progress>0&&progress<1){const L=e.line.getTotalLength();q=(e.main&&e.idx>=route.length/2?1-progress:progress);const pt=e.line.getPointAtLength(L*q);e.pulse.setAttribute('cx',pt.x);e.pulse.setAttribute('cy',pt.y);e.pulse.setAttribute('opacity',Math.sin(Math.PI*progress));}else e.pulse.setAttribute('opacity','0');
        if(e.main){const mx=(a.x+b.x)/2,my=(a.y+b.y)/2-off/2;e.film.setAttribute('x',mx-(mobile?4:6));e.film.setAttribute('y',my-(mobile?6:9));e.film.setAttribute('opacity',ease((progress-.65)*3));e.year.setAttribute('x',mx);e.year.setAttribute('y',my+25);e.year.setAttribute('opacity',(!mobile||route.length<5)&&route.length<10?settle:0);}
      }
      bg.setAttribute('opacity',1-fade*.76);
      if(t<3500)raf=requestAnimationFrame(draw);else raf=0;
    }
    raf=requestAnimationFrame(draw);return duration;
  };
})();
