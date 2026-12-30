/* Local silence detection. No audio leaves the browser until a spoken turn ends. */
(function(root) {
  'use strict';
  class VoiceActivityDetector {
    constructor(rate, options={}) {
      this.rate=rate;
      this.options={silence:1.3, shortSilence:1.05, tail:0.24, minSpeech:0.15, preRoll:0.25, maxTurn:28, ...options};
      this.reset();
    }
    reset() {
      this.noise=0.003;this.pre=[];this.preSamples=0;this.chunks=[];
      this.active=false;this.voiced=0;this.quiet=0;this.samples=0;
    }
    push(chunk) {
      const seconds=chunk.length/this.rate;
      const rms=Math.sqrt(chunk.reduce((sum,x)=>sum+x*x,0)/chunk.length);
      const speech=rms>Math.max(0.012,this.noise*3);
      if(!this.active&&!speech)this.noise=this.noise*0.98+Math.min(rms,0.02)*0.02;
      if(!this.active) {
        this.pre.push(chunk);this.preSamples+=chunk.length;
        while(this.pre.length>1&&this.preSamples-this.pre[0].length>this.options.preRoll*this.rate)this.preSamples-=this.pre.shift().length;
        if(!speech)return null;
        this.active=true;this.chunks=this.pre;this.samples=this.preSamples;this.pre=[];this.preSamples=0;
      } else {this.chunks.push(chunk);this.samples+=chunk.length;}
      if(speech){this.voiced+=seconds;this.quiet=0;}else this.quiet+=seconds;
      // Give longer reports room for a pause. Short answers can end earlier.
      const endPause=this.voiced<=1.2?Math.min(this.options.silence,this.options.shortSilence):this.options.silence;
      if(this.quiet>=endPause||this.samples/this.rate>=this.options.maxTurn) {
        // Only trim from the final silent run. Never remove an internal pause.
        let excess=(this.quiet-this.options.tail)*this.rate;
        while(this.chunks.length && excess>=this.chunks[this.chunks.length-1].length){
          excess-=this.chunks.pop().length;
        }
        const turn=this.voiced>=this.options.minSpeech?this.chunks:null;
        this.reset();return turn;
      }
      return null;
    }
  }
  if(typeof module!=='undefined'&&module.exports)module.exports=VoiceActivityDetector;
  else root.VoiceActivityDetector=VoiceActivityDetector;
})(globalThis);
