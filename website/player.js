// Demo player: both tracks run together and the unselected one is muted, so switching keeps your place.
(() => {
  // loudest point in each 1/480th of the real demo files, 0-99
  const PEAKS = {
    band: [10,15,17,11,7,27,18,14,13,29,27,17,13,13,11,8,6,52,31,22,18,12,11,13,22,30,20,17,28,23,12,8,21,15,6,5,24,18,15,11,41,32,19,13,15,11,7,24,38,29,20,14,14,13,12,36,30,21,14,24,17,9,8,17,11,5,10,24,15,14,23,34,24,19,12,10,6,7,43,37,26,18,16,13,13,31,34,25,20,33,25,17,13,22,14,7,6,26,15,13,28,32,20,16,25,16,11,8,48,43,23,24,14,13,13,33,34,23,16,23,19,11,9,18,10,7,22,19,15,14,39,24,18,14,17,14,11,45,43,31,22,14,12,13,19,33,19,18,26,22,11,8,17,10,7,22,22,16,14,33,35,21,19,14,11,7,41,45,30,23,18,12,13,12,35,26,18,26,22,14,9,23,12,7,6,20,15,16,39,33,23,16,18,15,9,14,47,44,28,17,12,13,13,44,25,17,15,28,18,11,10,8,3,3,15,10,13,12,30,22,20,14,24,16,12,62,86,66,44,33,25,25,25,51,47,38,32,51,28,23,15,40,17,9,39,45,28,24,74,60,42,32,40,36,24,15,98,56,38,29,21,19,23,44,53,33,31,39,42,22,14,41,32,13,7,45,37,24,21,90,72,44,29,30,24,14,12,99,62,39,28,23,21,23,44,67,44,34,42,42,23,16,41,23,13,6,50,37,24,26,66,58,35,27,32,25,19,31,68,44,37,37,29,24,30,52,56,47,30,54,41,24,14,37,24,15,6,45,29,22,47,68,47,34,55,50,38,21,83,86,48,38,25,21,22,23,55,42,29,38,42,34,21,38,23,14,10,34,34,25,20,79,59,31,28,25,17,12,72,76,57,34,23,20,22,43,63,45,30,40,39,20,14,35,22,12,20,43,27,26,86,75,44,28,23,16,15,31,91,69,45,36,22,23,22,54,49,30,44,45,24,14,35,25,12,7,44,25,24,59,85,57,37,41,35,30,19,74,62,45,26,24,22,21,68,79,43,41,67,39,17,22,10,20,10,29,23,22,21,67,42,40,32,38,27,30,49,52,39,34,26,19,20,26,39,29,23,17,14,10],
    drums: [12,33,29,14,9,38,27,14,8,36,10,4,4,3,2,1,1,44,23,11,6,4,3,2,38,29,4,4,36,29,14,7,40,27,13,8,38,23,12,8,41,9,4,3,3,1,0,29,43,20,10,5,4,2,2,35,10,3,2,36,20,9,6,34,18,8,15,36,15,7,37,18,5,3,2,2,1,0,46,26,12,8,5,3,2,40,34,7,4,37,25,13,7,40,23,12,7,41,21,12,39,21,7,4,36,24,13,7,47,27,13,8,5,4,3,36,14,4,4,38,22,10,7,40,20,12,39,34,15,9,39,9,4,3,3,1,1,51,42,19,11,5,3,2,23,43,5,4,41,28,15,8,38,21,9,34,38,17,8,39,10,6,4,2,2,1,42,46,18,11,6,4,2,2,41,7,3,37,30,13,8,40,24,13,8,40,20,10,40,18,6,4,3,2,1,0,48,22,10,6,4,3,2,41,11,4,3,41,22,10,19,16,3,3,20,8,23,6,31,8,30,5,31,5,3,90,99,57,37,28,34,22,21,67,27,22,18,75,36,17,13,69,29,15,71,74,26,10,76,25,13,9,8,4,4,3,89,47,16,8,8,4,4,74,60,16,8,73,72,26,10,79,51,21,9,78,49,19,7,69,19,10,6,6,3,2,2,86,35,15,6,5,3,3,76,51,16,8,69,47,18,8,72,48,19,10,80,44,17,6,74,18,9,7,6,3,3,48,87,31,14,7,5,3,3,65,23,14,7,73,49,18,8,76,39,14,7,75,30,12,83,66,16,10,71,52,24,10,89,56,23,9,7,4,3,3,74,14,7,65,70,26,9,71,46,19,10,72,42,17,7,65,16,8,7,4,3,2,83,53,22,11,5,4,3,77,58,16,8,73,49,19,10,73,39,15,38,72,26,13,81,28,17,8,7,3,2,2,86,34,15,8,5,3,4,67,17,9,45,73,26,13,75,50,20,9,74,40,16,76,52,15,7,7,4,3,2,85,39,15,7,5,3,3,76,17,12,7,72,34,13,37,18,33,15,41,10,5,3,97,48,45,37,39,48,39,67,45,28,21,18,15,14,50,30,11,9,8,6,6]
  };
  const box = document.getElementById("player"), play = document.getElementById("play"),
    shape = document.getElementById("play-shape"), seek = document.getElementById("seek"), time = document.getElementById("time");
  const lanes = [...box.querySelectorAll(".lane")].map(el => ({
    name: el.dataset.track, radio: el.querySelector("input"), canvas: el.querySelector("canvas"), audio: el.querySelector("audio")
  }));
  const lead = lanes[0].audio, LENGTH = 40;
  const active = () => lanes.find(l => l.radio.checked);
  const clock = s => Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");

  function draw() {
    const at = lead.currentTime / LENGTH;
    for (const l of lanes) {
      const c = l.canvas, r = devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight;
      if (c.width !== Math.round(w * r) || c.height !== Math.round(h * r)) { c.width = Math.round(w * r); c.height = Math.round(h * r); }
      const g = c.getContext("2d"), on = l.radio.checked, bars = Math.min(480, Math.floor(w / 2)), step = 480 / bars;
      g.setTransform(r, 0, 0, r, 0, 0);
      g.clearRect(0, 0, w, h);
      for (let i = 0; i < bars; i++) {
        const from = Math.floor(i * step), v = Math.max(...PEAKS[l.name].slice(from, Math.max(from + 1, Math.floor((i + 1) * step)))) / 99;
        g.fillStyle = on ? (i / bars < at ? "#ff9a3d" : "#8ccfff") : "#3f5f8a";
        const tall = Math.max(1, v * (h - 14));
        g.fillRect(i * w / bars, (h - tall) / 2, Math.max(1, w / bars - .7), tall);
      }
      g.fillStyle = "#fff";
      g.fillRect(Math.min(w - 2, at * w), 0, 2, h);
    }
    seek.value = lead.currentTime;
    seek.setAttribute("aria-valuetext", clock(lead.currentTime) + " of 0:40");
    time.textContent = clock(lead.currentTime) + " / 0:40";
  }
  function tick() { draw(); if (!lead.paused) requestAnimationFrame(tick); }
  function choose() {
    for (const l of lanes) l.audio.muted = !l.radio.checked;
    for (const l of lanes) if (Math.abs(l.audio.currentTime - lead.currentTime) > .04) l.audio.currentTime = lead.currentTime;
    draw();
  }
  function state() {
    const on = !lead.paused;
    shape.setAttribute("d", on ? "M6 4h4v16H6zM14 4h4v16h-4z" : "M7 4v16l13-8z");
    play.setAttribute("aria-label", on ? "Pause demo" : "Play demo");
    if (on) requestAnimationFrame(tick);
  }
  play.addEventListener("click", async () => {
    if (!lead.paused) { lanes.forEach(l => l.audio.pause()); return; }
    choose();
    try { await Promise.all(lanes.map(l => l.audio.play())); }
    catch { lanes.forEach(l => l.audio.pause()); time.textContent = "The demo couldn't play. Reload the page to try again."; }
  });
  seek.addEventListener("input", () => { const t = +seek.value; lanes.forEach(l => { l.audio.currentTime = t; }); draw(); });
  lanes.forEach(l => l.radio.addEventListener("change", choose));
  lead.addEventListener("play", state);
  lead.addEventListener("pause", state);
  lead.addEventListener("ended", () => { lanes.forEach(l => { l.audio.pause(); l.audio.currentTime = 0; }); state(); draw(); });
  lead.addEventListener("seeked", draw);

  box.classList.add("ready");
  play.hidden = seek.hidden = time.hidden = false;
  new ResizeObserver(draw).observe(box);
  choose();
})();
