/* Editorial route poster: every person and film appears exactly once. */
window.CinemaCard={async make({people,films}){
 await Promise.race([document.fonts.ready,new Promise(r=>setTimeout(r,1500))]);
 const c=document.createElement('canvas'), W=1080, step=244, top=240, H=top+step*films.length+242;
 c.width=W;c.height=H;const ctx=c.getContext('2d');const gold='#c8b17a',white='#f7f7f7',muted='#c4beb0',ink='#111111';
 const display=getComputedStyle(document.documentElement).getPropertyValue('--display').trim()||'Arial';
 const body=getComputedStyle(document.documentElement).getPropertyValue('--body').trim()||'Arial';
 const text=(s,x,y,size,color=white,weight=500,font=display)=>{ctx.fillStyle=color;ctx.font=`${weight} ${size}px ${font}`;ctx.fillText(s,x,y);};
 const fit=(s,x,y,max,size,color=white,weight=600,font=display)=>{ctx.font=`${weight} ${size}px ${font}`;while(ctx.measureText(s).width>max&&size>15){ctx.font=`${weight} ${--size}px ${font}`;}ctx.fillStyle=color;ctx.fillText(s,x,y,max);};
 function lines(s,x,y,max,size,maxLines=3,color=white,font=body){ctx.font=`500 ${size}px ${font}`;ctx.fillStyle=color;const words=s.split(/\s+/),out=[];let row='';for(const word of words){const next=row?row+' '+word:word;if(row&&ctx.measureText(next).width>max){out.push(row);row=word;}else row=next;}if(row)out.push(row);if(out.length>maxLines){out[maxLines-1]+='…';out.length=maxLines;}out.forEach((line,i)=>{fit(line,x,y+i*size*1.22,max,size,color,500,font);});}
 function line(x,y,x2,y2,color=gold){ctx.strokeStyle=color;ctx.lineWidth=1.6;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x2,y2);ctx.stroke();}
 function disk(x,y){ctx.fillStyle=gold;ctx.beginPath();ctx.arc(x,y,5,0,Math.PI*2);ctx.fill();}
 function load(sources){return new Promise(async resolve=>{for(const src of sources||[]){const result=await new Promise(r=>{const im=new Image();if(/^https?:\/\//i.test(src)&&new URL(src,location.href).origin!==location.origin)im.crossOrigin='anonymous';im.referrerPolicy='no-referrer';let done=false;const finish=v=>{if(done)return;done=true;clearTimeout(timer);r(v);};const timer=setTimeout(()=>finish(null),3000);im.onload=()=>finish(im);im.onerror=()=>finish(null);im.src=src;});if(result){resolve(result);return;}}resolve(null);});}
 const [portraits,posters]=await Promise.all([Promise.all(people.map(p=>load(p.sources))),Promise.all(films.map(f=>load(f.sources)))]);
 function photo(im,x,y,w,h,placeholder,contain=false){ctx.fillStyle='#27251f';ctx.fillRect(x,y,w,h);if(im){const scale=contain?Math.min(w/im.naturalWidth,h/im.naturalHeight):Math.max(w/im.naturalWidth,h/im.naturalHeight),dw=im.naturalWidth*scale,dh=im.naturalHeight*scale;ctx.save();ctx.beginPath();ctx.rect(x,y,w,h);ctx.clip();ctx.drawImage(im,x+(w-dw)/2,y+(h-dh)/2,dw,dh);ctx.restore();}else{ctx.save();ctx.textAlign='center';text(placeholder,x+w/2,y+h*.54,35,gold);ctx.restore();}}
 ctx.fillStyle=ink;ctx.fillRect(0,0,W,H);ctx.fillStyle=gold;ctx.fillRect(52,42,76,5);
 text('Связаны кино',52,117,65,white,600);
 const ys=films.map(f=>f.year),lo=Math.min(...ys),hi=Math.max(...ys),n=films.length;
 const plural=(v,forms)=>forms[v%100>=11&&v%100<=14?2:v%10===1?0:v%10>=2&&v%10<=4?1:2];
 text(`${n} ${plural(n,['фильм','фильма','фильмов'])}`,54,177,34,gold,500);text(`${hi-lo} ${plural(hi-lo,['год','года','лет'])}`,310,177,34,gold,500);
 ctx.textAlign='right';text(lo===hi?String(lo):`${lo} — ${hi}`,1028,177,34,muted,500);ctx.textAlign='left';line(52,202,1028,202,'#57503d');
 const axis=512, actorX=52,actorW=152,actorH=190, posterX=565,posterW=126,posterH=190;
 line(axis,top+actorH/2,axis,top+step*n+actorH/2,'#746442');
 people.forEach((person,i)=>{const y=top+i*step,cy=y+actorH/2;photo(portraits[i],actorX,y,actorW,actorH,person.name.split(/\s+/).slice(0,2).map(s=>s[0]).join(''));lines(person.name,226,y+72,260,32,3,white,display);line(465,cy,axis,cy,'#746442');disk(axis,cy);});
 films.forEach((f,i)=>{const y=top+i*step+step/2,cy=y+posterH/2;line(axis,cy,posterX,cy,'#746442');disk(axis,cy);photo(posters[i],posterX,y,posterW,posterH,String(f.year),true);text(String(f.year),714,y+40,40,gold,600);lines(f.title,714,y+78,312,27,4,white,body);});
 line(52,H-32,1028,H-32,'#57503d');
 return new Promise((resolve,reject)=>c.toBlob(b=>b?resolve(b):reject(Error('PNG encoding failed')),'image/png'));
}};
