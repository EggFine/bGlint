() => {
    const {info}=current;
    // One pixel at (0.5, 0.5). Bilinear texel averages then fractional LOD, per layer.
    const sample=(m,j)=>{
        const value=[0,0,0,0];
        for(const y of [Math.floor((m.h-1)/2),Math.ceil((m.h-1)/2)])
            for(const x of [Math.floor((m.w-1)/2),Math.ceil((m.w-1)/2)])
                for(let c=0;c<4;c++)value[c]+=m.data[((j*m.h+y)*m.w+x)*4+c]/1020;
        return value;
    };
    const unit=v=>v.map(x=>x/Math.hypot(...v));
    const dot=(v,w)=>v.reduce((sum,x,i)=>sum+x*w[i],0);
    const eye=unit([.35,.11,1]);
    let max=0,sum=0,checks=0;
    for(const degrees of [-148,-50,32,120]){
        el("angle").value=degrees;
        const a=degrees*Math.PI/180;
        const light=unit([.52*Math.cos(a),.52*Math.sin(a),1]);
        const half=unit(eye.map((x,i)=>x+light[i]));
        function shade([x,y,r,weight]){
            x=2*x-1; y=2*y-1;
            const n=unit([x,y,Math.sqrt(Math.max(0,1-x*x-y*y))]);
            const v=dot(n,eye),l=dot(n,light),h=dot(n,half);
            if(Math.min(v,l,h)<=0)return 0;
            const b=Math.max(.075,r)**4,d=1+(b-1)*h*h;
            const root=x=>Math.sqrt(x*x*(1-b)+b);
            return weight*.5*l*b/(Math.PI*d*d*(l*root(v)+v*root(l)));
        }
        for(let level=0;level<=info.last;level+=.25){
            const lo=info.chain[Math.floor(level)],hi=info.chain[Math.ceil(level)],t=level%1;
            let total=0;
            for(let j=0;j<2;j++){
                const a=sample(lo,j),b=sample(hi,j);
                total+=shade(a.map((x,i)=>x+(b[i]-x)*t));
            }
            el("lod").value=level;draw();
            const pixel=new Uint8Array(4);
            gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
            const error=Math.abs(pixel[0]-Math.round(255*(total/(1+total))**(1/2.2)));
            max=Math.max(max,error);sum+=error;checks++;
        }
    }
    if(!Number.isFinite(max) || max>8) throw Error("Unexpected dual transition error "+max);
    return {checks,max,mean:sum/checks};
}
