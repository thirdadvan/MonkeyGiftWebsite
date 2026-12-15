(() => {
  const root = document.querySelector('#shared-memory');
  const track = root.querySelector('.story-track');
  const cards = [...track.querySelectorAll('.story-card')];
  const previous = root.querySelector('.story-prev');
  const next = root.querySelector('.story-next');
  const status = root.querySelector('.story-position');
  const guide = root.querySelector('.memory-guide');
  const pose = root.querySelector('.memory-guide-pose');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let scrollTween, context, poseTween, resizeTimer;
  let current = 0;
  let jumpingNow = false;
  // Add a real clip URL to data-reaction-src to replace the still with a reaction video.
  root.querySelectorAll('.story-visual[data-reaction-src]').forEach(media => {
    if (!media.dataset.reactionSrc.trim()) return;
    const preview = media.querySelector('.preview');
    const video = document.createElement('video');
    video.controls = true; video.playsInline = true; video.preload = 'none';
    video.poster = preview.querySelector('img').src;
    video.src = media.dataset.reactionSrc;
    video.setAttribute('aria-label', 'Gift recipient reaction video');
    if (media.dataset.reactionCaptions) {
      const captions = document.createElement('track');
      captions.kind = 'captions'; captions.srclang = 'en'; captions.label = 'English';
      captions.src = media.dataset.reactionCaptions; video.append(captions);
    }
    preview.replaceWith(video);

  });
  function indexAtScroll() {
    const left = track.getBoundingClientRect().left;
    return cards.reduce((best, card, i) => Math.abs(card.getBoundingClientRect().left-left) < Math.abs(cards[best].getBoundingClientRect().left-left) ? i : best, 0);
  }
  function updateControls() {
    current = indexAtScroll();
    previous.disabled = current === 0;
    next.disabled = current === cards.length-1;
    status.textContent = `Story ${current+1} of ${cards.length}`;
  }
  function goTo(index) {
    index = Math.max(0, Math.min(cards.length-1,index));
    const x = cards[index].getBoundingClientRect().left-track.getBoundingClientRect().left+track.scrollLeft;
    scrollTween?.kill();
    if (window.gsap && !reduced.matches) {
      track.style.scrollSnapType = 'none';
      scrollTween = gsap.to(track, {scrollLeft:x, duration:.6, ease:'power2.inOut', onComplete() {track.style.scrollSnapType='';updateControls();}});
    } else { track.scrollTo({left:x,behavior:'instant'}); updateControls(); }
  }
  previous.addEventListener('click',()=>goTo(current-1));
  next.addEventListener('click',()=>goTo(current+1));
  track.addEventListener('scroll', updateControls, {passive:true});
  track.addEventListener('pointerdown',()=>{scrollTween?.kill();track.style.scrollSnapType='';});
  track.addEventListener('keydown',e=>{if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();goTo(current+(e.key==='ArrowRight'?1:-1));}});
  function showFrame(frame) {
    pose.classList.remove('jump-pose','question-pose');
    frame = Math.max(0,Math.min(239,Math.round(frame)));
    pose.style.backgroundPosition = `${frame%18*100/17}% ${Math.floor(frame/18)*100/13}%`;
  }
  function act(kind) {
    guide.classList.toggle('intro-floating',kind==='intro');
    if (jumpingNow) return;
    poseTween?.kill();
    if(reduced.matches) {showFrame(69);return;}
    if(kind==='question') {
      const pointing={frame:0};
      poseTween=gsap.to(pointing,{frame:35,duration:1.4,ease:'none',onUpdate(){
        const f=Math.round(pointing.frame);
        pose.classList.remove('jump-pose');pose.classList.add('question-pose');
        pose.style.backgroundPosition=`${f%12*100/11}% ${Math.floor(f/12)*100/2}%`;
      }});
      return;
    }
    const acting={frame:kind==='story'?156:0};
    const end=kind==='question'?155:kind==='story'?191:69;
    poseTween=gsap.to(acting,{frame:end,duration:kind==='story'?1.8:2.1,ease:'none',onUpdate:()=>showFrame(acting.frame)});
  }
  function setup() {
    context?.revert(); poseTween?.kill(); jumpingNow=false;
    if(location.hash!=='#shared-memory') {guide.hidden=true;return;}
    guide.hidden=false;
    if(!window.gsap || !window.ScrollTrigger || reduced.matches) {
      guide.style.transform=''; showFrame(69); return;
    }
    gsap.registerPlugin(ScrollTrigger);
    context=gsap.context(()=>{
      gsap.set(guide,{clearProps:'transform'});
      showFrame(0);
      const sections=['.product-intro','.questions','.stories','.memory-finale'];
      const kinds=['intro','question','story','finale'];
      sections.forEach((selector,i)=>{
        ScrollTrigger.create({trigger:root.querySelector(selector),start:'top 60%',
          onEnter:()=>act(kinds[i]),onEnterBack:()=>act(kinds[i])});
      });
      // Restore the appropriate pose when entering midway through the page.
      let active=0;
      sections.forEach((selector,i)=>{if(root.querySelector(selector).getBoundingClientRect().top<innerHeight*.6) active=i;});
      act(kinds[active]);
    },root);
    ScrollTrigger.refresh();
  }
  window.addEventListener('hashchange',()=>requestAnimationFrame(setup));
  window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>{setup();updateControls();},180);});
  reduced.addEventListener('change',setup);
  window.addEventListener('load',setup);
  updateControls();setup();
})();
