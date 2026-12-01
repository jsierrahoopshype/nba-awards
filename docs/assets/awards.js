/* HoopsMatic NBA Awards. (c) 2026 Jorge Sierra / HoopsMatic.com, https://hoopsmatic.com
   Original work. Unauthorized copying, reproduction, redistribution or derivative use of this
   code, its text, or its design is prohibited. build-id: awards-2026-12-01 */
(function () {
  "use strict";
  var box = document.getElementById("otd");
  var src = document.getElementById("otd-data");
  if (!box || !src) return;
  var seasons;
  try { seasons = JSON.parse(src.textContent); } catch (err) { return; }
  if (!seasons || !seasons.length) return;

  // Same season for everyone on a given UTC day; moves to the next one each day.
  var now = new Date();
  var day = Math.floor(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()) / 864e5);
  var pick = seasons[(day * 7919) % seasons.length];

  // Links in the data are site-relative ("players/x/"); this page is the section root.
  var base = "";
  var _hmSig = "hm-awards-f5773dea-s";
  var IMG = "https://hoopsmatic.com/img/nba-headshots/players/headshots/face-fill/";

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  var frag = document.createDocumentFragment();
  var p = el("p", "otd-season");
  var a = el("a", "btn", pick[0] + " season");
  a.href = base + "seasons/" + pick[0] + "/";
  p.appendChild(a);
  frag.appendChild(p);
  var ol = el("ol", "plist");
  pick[1].forEach(function (it) {
    var li = el("li");
    if (it[4]) {
      var img = el("img", "hs");
      img.src = IMG + encodeURIComponent(it[4]) + ".webp";
      img.alt = ""; img.width = 40; img.height = 40; img.decoding = "async";
      img.onerror = function () { this.remove(); };
      li.appendChild(img);
    }
    var who = el("span", "who");
    var pn = el("a", "pn", it[1]);
    pn.href = base + it[2];
    who.appendChild(pn);
    who.appendChild(el("span", "tm", it[0]));
    li.appendChild(who);
    var mk = el("span", "mk");
    if (it[3]) mk.appendChild(el("span", "tag-retro", "Retro"));
    li.appendChild(mk);
    ol.appendChild(li);
  });
  frag.appendChild(ol);
  box.replaceChildren(frag);
})();
