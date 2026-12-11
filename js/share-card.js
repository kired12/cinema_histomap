/* Self-contained, downloadable editorial graphic; no external images or CORS dependencies. */
window.CinemaCard={async make({people,films,mode,href}){
 await Promise.race([document.fonts.ready,new Promise(r=>setTimeout(r,1500))]);
 const c=document.createElement('canvas'), W=1080, rows=films.length, H=510+rows*132;
 c.width=W;c.height=H;const ctx=c.getContext('2d');const gold='#c8b17a',white='#f7f7f7',muted='#c4beb0';
 const display=getComputedStyle(document.documentElement).getPropertyValue('--display').trim()||'Arial';
 const body=getComputedStyle(document.documentElement).getPropertyValue('--body').trim()||'Arial';
 const text=(s,x,y,size,color=white,weight=500,font=display)=>{ctx.fillStyle=color;ctx.font=`${weight} ${size}px ${font}`;ctx.fillText(s,x,y);};
 function fit(s,x,y,max,size,color=white,weight=600,font=display){
   ctx.font=`${weight} ${size}px ${font}`;
   while(ctx.measureText(s).width>max&&size>15){
     size--;
     ctx.font=`${weight} ${size}px ${font}`;
   }
   ctx.fillStyle=color;
   ctx.fillText(s,x,y,max);
 }

 const line=(x,y,x2,y2,color=gold)=>{ctx.strokeStyle=color;ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x2,y2);ctx.stroke();};
 ctx.fillStyle='#111111';ctx.fillRect(0,0,W,H);ctx.fillStyle=gold;ctx.fillRect(0,0,W,10);
 text('Связаны кино',56,87,48,gold,600);text('ОСКАР · КИНЕМАТОГРАФИЧЕСКИЙ МАРШРУТ',56,125,18,muted,500,body);
 fit(people[0].name,56,200,970,62);fit('→ '+people.at(-1).name,56,273,970,62,gold);
 const ys=films.map(f=>f.year),lo=Math.min(...ys),hi=Math.max(...ys);text(`${lo===hi?lo:lo+' — '+hi}  /  ${films.length} ${films.length===1?'фильм':films.length<5?'фильма':'фильмов'}`,56,320,26,muted,500,body);
 line(56,350,1024,350,'#544a35');
 films.forEach((f,i)=>{const y=385+i*132;if(i<rows-1)line(83,y+10,83,y+144,'#716343');ctx.fillStyle=gold;ctx.beginPath();ctx.arc(83,y+12,7,0,Math.PI*2);ctx.fill();text(String(f.year),110,y+30,33,gold,600);fit(f.title,256,y+30,765,34,white,600,body);fit(people[i].name+'  →  '+people[i+1].name,110,y+83,910,25,muted,500,body);});
 const bottom=H-68;line(56,bottom-30,1024,bottom-30,'#544a35');text('oscars.kired.media',56,bottom+5,35,gold,600);text(mode==='temporal'?'В порядке выхода фильмов':'Любые годы',56,bottom+35,20,muted,400,body);
 return new Promise((resolve,reject)=>c.toBlob(b=>b?resolve(b):reject(Error('PNG encoding failed')),'image/png'));
}};
