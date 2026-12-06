/* ============================================================
   media.js: video playback and prewarming of nearby pages. It runs
   after deck.js, when the slides are already expanded into reveal
   steps.

   data-media sets the video role:
   demo     (default) starts from the beginning when the slide opens;
   scene    background of a shared scene. It keeps its position across
            pages with the same data-scene, hidden copies do not play;
   manual   never starts on its own, the video keeps its controls.

   Options: loop, data-playback-rate="1.5", data-rewind (after the end
   the video rewinds fast and starts again, data-rewind-ms sets the
   rewind length), data-sound (keep the sound on autoplay).

   Rules:
   - only the video on the open page plays, hidden ones stay paused.
     On a phone every playing video holds a hardware decoder;
   - between states of one slide and between pages of one scene the
     video keeps its position instead of starting over;
   - printing, a hidden tab and motion turned off pause the video and
     cancel the rewind;
   - a rejected play() is not silent. The manager retries after layout
     and on the next viewer gesture, and a blocked video gets controls.

   Prewarming: .deck[data-prewarm-images] (3 pages by default) and
   .deck[data-prewarm-videos] (1 page) set the radius. Beyond
   data-release-videos (4 pages) the manager releases a loaded video,
   so a long pass through the deck does not pile up decoders and
   memory. With data saver on, videos are not prewarmed.
   ============================================================ */

(() => {
  const deck = document.querySelector('.deck');
  const slidesRoot = deck?.querySelector('.slides');
  if (!slidesRoot || !window.craftDeck) return;

  const number = (value, fallback) => {
    const parsed = Number(value);
    return Number.isFinite(parsed) && parsed >= 0 ? parsed : fallback;
  };
  const connection = navigator.connection;
  const saveData = Boolean(connection?.saveData) || /(^|-)2g$/.test(connection?.effectiveType || '');
  // A radius counts whole pages, so 2.5 means 2. The release pass walks
  // page indexes from the radius, and a fractional bound finds no page.
  const radius = (value, fallback) => Math.floor(number(value, fallback));
  const imageRadius = radius(deck.dataset.prewarmImages, saveData ? 1 : 3);
  const videoRadius = saveData ? 0 : radius(deck.dataset.prewarmVideos, 1);
  const releaseRadius = Math.max(videoRadius + 1, radius(deck.dataset.releaseVideos, 4));

  const pageOf = (element) => element.closest('.slide');
  const role = (video) => (['demo', 'scene', 'manual'].includes(video.dataset.media) ? video.dataset.media : video.dataset.scene ? 'scene' : 'demo');

  let printing = false;
  const addedControls = new WeakSet();
  const rewinds = new Map();
  const lastTime = new Map();
  // The same recording on nearby pages: copies of one slide across
  // reveal steps, or an explicit shared scene.
  const identity = new Map();
  const prepared = new WeakSet();
  // Videos that may be playing, so a pass over playing videos does not
  // walk the whole deck. A video enters on play and leaves once a pass
  // finds it paused.
  const started = new Set();

  // The page the last release pass was centered on. Every video beyond
  // the release radius of it is already released or was never loaded.
  // null means no pass yet, so the next one checks the whole deck.
  let releasedAround = null;
  const releaseLater = new Set();
  // Index of the open page. Only its videos may play.
  let openIndex = -1;

  // Pages and their videos, indexed by page once. A step then touches
  // only the pages near the open one, so its cost does not grow with the
  // length of the deck. deck.js creates the pages once, but a deck-local
  // mechanic may replace them. A change in the list of pages marks the
  // index stale, and the next use rebuilds it.
  let pages = [];
  let videos = [];
  let videosByPage = [];
  const pageIndex = new Map();
  let stale = true;
  const pageWatch = new MutationObserver(() => { stale = true; });
  pageWatch.observe(slidesRoot, { childList: true });

  function reindex() {
    // takeRecords sees a change made earlier in this same task, before
    // the observer callback runs.
    if (pageWatch.takeRecords().length) stale = true;
    if (!stale) return;
    stale = false;
    pages = [...slidesRoot.querySelectorAll(':scope > .slide')];
    videos = [...slidesRoot.querySelectorAll('video')];
    pageIndex.clear();
    pages.forEach((page, index) => pageIndex.set(page, index));
    videosByPage = pages.map((page) => [...page.querySelectorAll('video')]);
    videosByPage.forEach((list, index) => list.forEach((video, position) => {
      if (prepared.has(video)) return;
      identity.set(video, video.dataset.scene ? `scene:${video.dataset.scene}` : `${pages[index].dataset.key}:${position}`);
      prepare(video);
    }));
    // New pages have no release history, so the next pass checks them all.
    releasedAround = null;
    openIndex = pages.findIndex((page) => page.hasAttribute('data-active'));
  }

  const indexOf = (element) => pageIndex.get(pageOf(element)) ?? -1;
  const videosAt = (index) => videosByPage[index] ?? [];

  function rate(video) {
    return number(video.dataset.playbackRate, 1) || 1;
  }

  function applyRate(video) {
    const value = rate(video);
    video.defaultPlaybackRate = value;
    if (video.playbackRate !== value) video.playbackRate = value;
  }

  function prepare(video) {
    prepared.add(video);
    // The manager decides on autoplay, otherwise hidden copies start on their own.
    video.autoplay = false;
    video.removeAttribute('autoplay');
    video.playsInline = true;
    if (!('sound' in video.dataset)) {
      video.muted = true;
      video.defaultMuted = true;
    }
    if (role(video) === 'manual') video.controls = true;
    if ('rewind' in video.dataset) video.loop = false;
    applyRate(video);
    // Some browsers reset the rate to the default on load() and on loop.
    // Set it again on every start.
    video.addEventListener('loadedmetadata', () => applyRate(video));
    video.addEventListener('play', () => applyRate(video));
    video.addEventListener('ended', () => {
      if ('rewind' in video.dataset) startRewind(video);
    });
    video.addEventListener('timeupdate', () => {
      if (!video.paused) lastTime.set(identity.get(video), video.currentTime);
    });
    // Controls can start a video too, not only play() below.
    video.addEventListener('play', () => started.add(video));
  }

  const motionActive = () => window.craftDeck.motion.active;
  const isActive = (video) => pageOf(video)?.hasAttribute('data-active') ?? false;
  const canPlay = () => !printing && !document.hidden && motionActive();

  function stopRewind(video) {
    const frame = rewinds.get(video);
    if (frame) cancelAnimationFrame(frame);
    rewinds.delete(video);
    pageOf(video)?.classList.remove('is-rewinding');
  }

  function startRewind(video) {
    if (!isActive(video) || !canPlay()) return;
    const total = number(video.dataset.rewindMs, 900);
    const from = video.duration || video.currentTime;
    const startedAt = performance.now();
    pageOf(video).classList.add('is-rewinding');
    const step = (now) => {
      if (!isActive(video) || !canPlay()) {
        stopRewind(video);
        return;
      }
      const progress = total === 0 ? 1 : Math.min(1, (now - startedAt) / total);
      const eased = 1 - (1 - progress) ** 3;
      video.currentTime = from * (1 - eased);
      if (progress < 1) {
        rewinds.set(video, requestAnimationFrame(step));
      } else {
        stopRewind(video);
        video.currentTime = 0;
        play(video);
      }
    };
    rewinds.set(video, requestAnimationFrame(step));
  }

  function markBlocked(video, blocked) {
    video.toggleAttribute('data-media-blocked', blocked);
    if (blocked && !video.controls) {
      video.controls = true;
      addedControls.add(video);
    } else if (!blocked && addedControls.has(video) && role(video) !== 'manual') {
      video.controls = false;
      addedControls.delete(video);
    }
  }

  function play(video) {
    restore(video);
    applyRate(video);
    started.add(video);
    const attempt = video.play();
    if (!attempt) return;
    attempt.then(() => markBlocked(video, false)).catch((error) => {
      // AbortError means the video was already paused when the page closed.
      if (error?.name !== 'AbortError' && isActive(video) && canPlay() && role(video) !== 'scene') markBlocked(video, true);
    });
  }

  function pause(video) {
    stopRewind(video);
    if (!video.paused) video.pause();
  }

  // The previously open page. The new copy takes its position from there.
  let previousPage = null;

  function enter(page) {
    const outgoing = previousPage ? videosAt(pageIndex.get(previousPage)) : [];
    for (const video of videosAt(pageIndex.get(page))) {
      if (role(video) === 'manual') continue;
      const key = identity.get(video);
      const predecessor = outgoing.find((item) => identity.get(item) === key);
      try {
        if (predecessor && predecessor.readyState > 0) {
          video.currentTime = predecessor.currentTime;
        } else if (role(video) === 'scene' && lastTime.has(key)) {
          video.currentTime = lastTime.get(key);
        } else {
          video.currentTime = 0;
        }
      } catch {
        // The position is not available yet, so the video starts from the beginning.
      }
    }
  }

  // Only the open page holds videos that should play. A video on another
  // page needs a pause only while it plays or rewinds, and started and
  // rewinds list exactly those.
  function sync() {
    reindex();
    const open = videosAt(openIndex);
    for (const video of new Set([...open, ...started, ...rewinds.keys()])) {
      if (!isActive(video) || !canPlay()) {
        pause(video);
        continue;
      }
      if (role(video) === 'manual') continue;
      if (video.paused && !rewinds.has(video)) play(video);
    }
    started.forEach((video) => { if (video.paused) started.delete(video); });
    if (!motionActive()) {
      // With motion off the video does not start on its own, but the viewer
      // can start it. A scene background needs no controls, it is decoration.
      open.filter((video) => isActive(video) && role(video) !== 'scene').forEach((video) => markBlocked(video, true));
    }
  }

  function retry() {
    if (!canPlay()) return;
    reindex();
    for (const video of videosAt(openIndex)) {
      if (isActive(video) && video.paused && role(video) !== 'manual' && !rewinds.has(video)) play(video);
    }
  }

  function syncLater() {
    sync();
    requestAnimationFrame(retry);
    setTimeout(retry, 400);
  }

  // ---------- prewarming and release ----------

  const warmedImages = new WeakSet();

  function release(video) {
    if (isActive(video) || !video.paused || video.hasAttribute('data-media-released')) return;
    if (video.readyState === 0 && video.networkState !== HTMLMediaElement.NETWORK_LOADING) return;
    const sources = [video, ...video.querySelectorAll('source')];
    sources.forEach((element) => {
      const value = element.getAttribute('src');
      if (value) {
        element.dataset.mediaSrc = value;
        element.removeAttribute('src');
      }
    });
    video.setAttribute('data-media-released', '');
    video.preload = 'none';
    video.load();
  }

  function restore(video) {
    if (!video.hasAttribute('data-media-released')) return;
    [video, ...video.querySelectorAll('source')].forEach((element) => {
      if (element.dataset.mediaSrc) {
        element.setAttribute('src', element.dataset.mediaSrc);
        delete element.dataset.mediaSrc;
      }
    });
    video.removeAttribute('data-media-released');
    video.load();
  }

  function warmVideo(video) {
    if (!video.paused) return;
    restore(video);
    if (video.preload !== 'auto') {
      video.preload = 'auto';
      if (video.readyState < HTMLMediaElement.HAVE_FUTURE_DATA) video.load();
    }
  }

  function warmImage(image) {
    if (warmedImages.has(image)) return;
    warmedImages.add(image);
    image.loading = 'eager';
    image.decode?.().catch(() => {});
  }

  function prewarm(current) {
    const reach = Math.max(imageRadius, releaseRadius);
    // Nearest pages first. On a slow network the next slide gets
    // bandwidth before a distant one.
    for (let distance = 0; distance <= reach; distance += 1) {
      for (const index of distance ? [current + distance, current - distance] : [current]) {
        const page = pages[index];
        if (!page) continue;
        if (distance <= imageRadius) page.querySelectorAll('img').forEach(warmImage);
        if (distance <= videoRadius) videosAt(index).forEach(warmVideo);
      }
    }
    // A video to release can sit only on a page that just left the release
    // radius. A jump across the deck leaves the whole old radius behind.
    // release() skips a video that still plays, and the previous page may
    // still play here, since sync() pauses it after this pass. Such a
    // video waits for the next pass in releaseLater.
    const leaving = new Set(releaseLater);
    releaseLater.clear();
    if (releasedAround === null) {
      videos.forEach((video) => leaving.add(video));
    } else {
      for (let index = releasedAround - releaseRadius; index <= releasedAround + releaseRadius; index += 1) {
        videosAt(index).forEach((video) => leaving.add(video));
      }
    }
    leaving.forEach((video) => {
      if (Math.abs(indexOf(video) - current) <= releaseRadius) return;
      release(video);
      if (!video.paused) releaseLater.add(video);
    });
    releasedAround = current;
  }

  // A contained frame gets its own aspect ratio so the border follows it
  // instead of staying wider. See .frame > .media-contain in the theme.
  function fit(element) {
    const width = element.naturalWidth || element.videoWidth;
    const height = element.naturalHeight || element.videoHeight;
    if (!width || !height) return;
    element.style.setProperty('--media-ratio', String(width / height));
    // The figure sizes its media column from the frame, so a narrow image
    // does not leave a wide gap before the text.
    element.parentElement.style.setProperty('--media-ratio', String(width / height));
  }
  slidesRoot.querySelectorAll('.frame > .media-contain').forEach((element) => {
    fit(element);
    element.addEventListener(element.tagName === 'VIDEO' ? 'loadedmetadata' : 'load', () => fit(element));
  });
  // The wipe uses the aspect ratio of its first frame for the whole area.
  slidesRoot.querySelectorAll('.wipe').forEach((wipe) => {
    const first = wipe.querySelector('.wipe-before');
    if (!first) return;
    const apply = () => {
      const width = first.naturalWidth || first.videoWidth;
      const height = first.naturalHeight || first.videoHeight;
      if (width && height) wipe.style.setProperty('--media-ratio', String(width / height));
    };
    apply();
    first.addEventListener(first.tagName === 'VIDEO' ? 'loadedmetadata' : 'load', apply);
  });

  // Distant videos do not download on page load.
  reindex();
  const initial = openIndex;
  videos.forEach((video) => {
    if (Math.abs(indexOf(video) - initial) > videoRadius) video.preload = 'none';
  });
  // Images are not touched here. By the time this script runs the parser
  // has already requested every <img>, so setting loading="lazy" now saves
  // nothing. Distant images carry loading="lazy" in the markup, and
  // prewarm() switches the ones near the open page to eager.

  addEventListener('craft-slidechange', (event) => {
    reindex();
    const page = event.detail.slide;
    openIndex = pageIndex.get(page) ?? -1;
    enter(page);
    previousPage = page;
    prewarm(openIndex);
    syncLater();
  });
  addEventListener('craft-motionchange', syncLater);
  for (const type of ['touchend', 'pointerup', 'click', 'keydown']) {
    document.addEventListener(type, retry, { capture: true, passive: true });
  }
  document.addEventListener('visibilitychange', sync);
  addEventListener('beforeprint', () => { printing = true; sync(); });
  addEventListener('afterprint', () => { printing = false; syncLater(); });

  window.craftMedia = Object.freeze({
    radius: { images: imageRadius, videos: videoRadius, release: releaseRadius },
    state: () => (reindex(), videos).map((video) => ({
      page: indexOf(video) + 1,
      identity: identity.get(video),
      role: role(video),
      active: isActive(video),
      paused: video.paused,
      currentTime: video.currentTime,
      duration: Number.isFinite(video.duration) ? video.duration : null,
      loop: video.loop || 'rewind' in video.dataset,
      playbackRate: video.playbackRate,
      expectedRate: rate(video),
      readyState: video.readyState,
      released: video.hasAttribute('data-media-released'),
      blocked: video.hasAttribute('data-media-blocked'),
      poster: Boolean(video.getAttribute('poster')),
    })),
  });

  if (initial >= 0) {
    previousPage = pages[initial];
    enter(pages[initial]);
    prewarm(initial);
  }
  syncLater();
})();
