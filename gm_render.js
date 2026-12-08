// SPDX-License-Identifier: GPL-2.0-only
// Offline instruments for the four General MIDI parts in the selected OpenMSX passage.
// The score supplies every note, note length, instrument, velocity, controller and rest.
'use strict';
const fs = require('fs');
const job = JSON.parse(fs.readFileSync(0,'utf8'));
const rate = job.rate, samples = Math.round(job.seconds*rate), tau = Math.PI*2;
const left = new Float32Array(samples), right = new Float32Array(samples);
function random(seed) {
    let n=seed>>>0;
    return () => { n=(Math.imul(n,1664525)+1013904223)>>>0; return n/2147483648-1; };
}
function frequency(key) { return 440*Math.pow(2,(key-69)/12); }
function strike(partials,key,seconds) {
    const f=frequency(key);
    const out=new Float32Array(Math.ceil(seconds*rate));
    for (const [multiple,amplitude,decay,cents,phase] of partials) {
        const pitch=f*multiple*Math.pow(2,cents/1200);
        if (pitch>16000) continue;
        const w=tau*pitch/rate, coeff=2*Math.cos(w);
        let older=Math.sin(phase-w), previous=Math.sin(phase), weight=amplitude;
        const fall=Math.exp(-decay/rate);
        for (let i=0;i<out.length;i++) {
            out[i]+=weight*previous;
            const next=coeff*previous-older;
            older=previous; previous=next; weight*=fall;
        }
    }
    return out;
}
function keyboard(key,duration) {
    const harmonics=[1,.53,.27,.16,.085,.12,.038,.03,.023,.014,.009,.007];
    const parts=[];
    for (let k=1;k<=harmonics.length;k++) {
        const h=k*Math.sqrt(1+.000055*k*k);
        const fall=.70+.40*Math.pow(k,.95)+(key-48)*.012;
        parts.push([h,harmonics[k-1]*.61,fall,-.5,.1*k],
                   [h,harmonics[k-1]*.39,fall*.94,1.15,.18*k]);
    }
    const a=strike(parts,key,duration+.64);
    const noise=random(834+key);
    let previous=0;
    for (let i=0;i<a.length;i++) {
        const t=i/rate,n=noise();
        const hammer=(n-previous)*.067*Math.exp(-t*112);
        previous=n;
        const onset=1-Math.exp(-t*420);
        const released=Math.exp(-Math.max(0,t-duration)*13.4);
        a[i]=.73*(a[i]*onset+hammer*Math.min(1,t*1200))*released;
    }
    return a;
}
function bass(key,duration) {
    const p=[];
    for (let h=1;h<=9;h++) {
        const a=[1,.43,.20,.14,.08,.048,.045,.02,.014][h-1];
        p.push([h,a,.32+h*.40,0,.1*h],[h,a*.42,2.1+h*1.6,2.2,.3*h]);
    }
    const b=strike(p,key,duration+.30);
    for (let i=0;i<b.length;i++) {
        const t=i/rate;
        b[i]=Math.tanh(b[i]*1.18)*Math.min(1,t/.005)*Math.exp(-Math.max(0,t-duration)*30);
    }
    return b;
}
function brass(key,duration) {
    const p=[];
    for (let h=1;h<=12;h++) {
        const a=(h===1?1:(.92+.40*Math.sin(h*2.35))/Math.pow(h,1.15));
        const phase=.12*Math.sin(h*3.1);
        p.push([h,.56*a,.18,-3.0,phase],[h,.44*a,.20,3.5,phase+.27]);
    }
    const b=strike(p,key,duration+.44);
    const freq=frequency(key);
    let one=0,two=0;
    for(let i=0;i<b.length;i++) {
        const t=i/rate;
        const attack=1-Math.exp(-t*38);
        const off=Math.exp(-Math.max(0,t-duration)*18);
        const cutoff=Math.min(8100,1.7*freq+Math.min(4600,8*freq)*attack*(.48+.52*Math.exp(-t*3)));
        const alpha=1-Math.exp(-tau*cutoff/rate);
        one+=alpha*(b[i]-one); two+=alpha*(one-two);
        b[i]=two*attack*off*.87;
    }
    return b;
}
function percussion(key,seed) {
    const duration={36:.44,38:.32,40:.20,42:.16,48:.42,54:.21,75:.18}[key];
    if (!duration) throw Error('Unsupported percussion note '+key);
    const a=new Float32Array(Math.ceil(duration*rate)),noise=random(seed);
    let low=0,mid=0,previous=0;
    for (let n=0;n<a.length;n++) {
        const t=n/rate, z=noise();
        low+=.20*(z-low); mid+=.50*(z-mid);
        const high=z-mid, band=mid-low, e=Math.exp;
        let v=0;
        switch(key) {
        case 36:
            v=.98*Math.sin(tau*(49*t+2.35*(1-e(-t*48))))*e(-t*15)+high*.43*e(-t*210);
            break;
        case 38:
            v=(Math.sin(tau*(182*t+.30*(1-e(-t*65))))*.55+Math.sin(tau*327*t)*.23)*e(-t*29)
                +(2.48*band+.17*high)*e(-t*23);
            break;
        case 40:
            v=.50*Math.sin(tau*(222*t+.24*(1-e(-t*67))))*e(-t*47)
                +(1.9*band+.17*high)*e(-t*43);
            break;
        case 42:
            v=(1.1*(z-previous)+.30*Math.sin(tau*6240*t)*Math.sin(tau*9911*t))*e(-t*53);
            break;
        case 48:
            v=(.88*Math.sin(tau*(157*t+.63*(1-e(-t*34))))+.18*Math.sin(tau*267*t))*e(-t*14)
                +.18*band*e(-t*80);
            break;
        case 54:
            v=(.82*(z-previous)+.36*Math.sin(tau*6124*t)*Math.sin(tau*3871*t)
                +.22*Math.sin(tau*7905*t)*Math.sin(tau*4321*t))*e(-t*32);
            break;
        case 75:
            v=(Math.sin(tau*2420*t)+.24*Math.sin(tau*3482*t))*e(-t*55);
            break;
        }
        // Every hit both begins and ends continuously.
        const end=Math.min(1,(a.length-1-n)/200);
        a[n]=v*Math.min(1,(n/rate)/.0014)*end;
        previous=z;
    }
    return a;
}

const cache=new Map();
function pitched(program,key,duration) {
    const id=[program,key,duration].join(',');
    if (!cache.has(id)) {
        const fn=({0:keyboard,38:bass,62:brass})[program];
        if (!fn) throw Error('Unsupported GM instrument '+program);
        cache.set(id,fn(key,duration/rate));
    }
    return cache.get(id);
}
function addMono(l,r,data,at,gain,pan) {
    const alpha=(Math.max(-1,Math.min(1,pan))+1)*Math.PI/4;
    const gl=gain*Math.cos(alpha),gr=gain*Math.sin(alpha);
    for(let i=0;i<data.length;i++) {
        const j=(at+i)%samples;
        l[j]+=gl*data[i];r[j]+=gr*data[i];
    }
}
const drumLevel={36:.86,38:.49,40:.24,42:.17,48:.32,54:.15,75:.12};
const drumPan={36:0,38:-.12,40:.10,42:-.3,48:.18,54:.37,75:-.28};
for(const [index,n] of job.notes.entries()) {
    const [at,duration,ch,program,key,vel,vol,pan,expr]=n;
    const percussive=ch===9;
    const voice=percussive ? percussion(key,0x363A+index*1777) : pitched(program,key,duration);
    let placement=(pan-64)/64;
    let gain;
    if (percussive) { gain=drumLevel[key];placement+=drumPan[key]; }
    else if (program===0) { gain=.28;placement+=-.15+(key-60)*.010; }
    else if (program===62) { gain=.27;placement+=.21+(key-67)*.007; }
    else { gain=.66; }
    gain*=Math.pow(vel/100,1.50)*(vol/100)*(expr/127);
    addMono(left,right,voice,at,gain,placement);
}
// Early reflections and room tail wrap around the same eight bars as the notes.
const reflections=[[.019,.10],[.031,.066],[.053,-.036],[.067,.053],[.103,.045],
                   [.148,-.037],[.212,.032],[.287,.025],[.367,-.017],[.453,.012],[.573,.008]];
const roomL=left.slice(),roomR=right.slice();
for (const [index,[seconds,gain]] of reflections.entries()) {
    const dl=Math.round(seconds*rate), dr=Math.round((seconds+.0043)*rate);
    const sl=index%2?left:right,sr=index%2?right:left;
    let l=0,r=0;
    for(let i=-500;i<samples;i++) {
        l+=.35*(sl[(i-dl+samples)%samples]-l); r+=.35*(sr[(i-dr+samples)%samples]-r);
        if(i>=0) {roomL[i]+=l*gain;roomR[i]+=r*gain;}
    }
}
const fxL=new Float32Array(samples), fxR=new Float32Array(samples), duck=new Float32Array(samples);
for(const event of job.effects) {
    const file=fs.readFileSync(event.file);
    const wave=new Float32Array(file.buffer,file.byteOffset,file.length/4);
    const count=Math.min(wave.length,Math.round(event.length*rate));
    const at=Math.round(event.time*rate), pos=(event.pan+1)*Math.PI/4;
    const gl=event.gain*Math.cos(pos),gr=event.gain*Math.sin(pos);
    for(let i=0;i<count;i++) {
        const u=(at+i)%samples;
        const fade=Math.min(1,i/(.019*rate),(count-1-i)/(.22*rate));
        fxL[u]+=wave[i]*gl*fade;fxR[u]+=wave[i]*gr*fade;
        const env=Math.min(1,i/(.095*rate),(count-1-i)/(.32*rate));
        duck[u]=Math.max(duck[u],event.duck*env);
    }
}
let power=0;
for(let i=0;i<samples;i++) power+=(roomL[i]*roomL[i]+roomR[i]*roomR[i])/2;
const music=.158/Math.sqrt(power/samples);
const output=Buffer.alloc(samples*8);
for(let i=0;i<samples;i++) {
    const gain=music*(1-duck[i]);
    const l=roomL[i]*gain+fxL[i],r=roomR[i]*gain+fxR[i];
    output.writeFloatLE(Math.tanh(l*1.25)/1.25,i*8);
    output.writeFloatLE(Math.tanh(r*1.25)/1.25,i*8+4);
}
fs.writeFileSync(job.output,output);
