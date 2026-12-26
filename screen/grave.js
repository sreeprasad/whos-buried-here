// Draws the graveyard from the data Python sends, and sends the player's moves back.
const FONTS = "https://fonts.googleapis.com/css2?family=Grenze+Gotisch:wght@600;700&family=Nunito:wght@500;700;800&display=swap";
const SERIF = "Grenze Gotisch,Georgia,serif";

function playerId() {
  const fresh = () => (crypto.randomUUID ? crypto.randomUUID() : "p" + Math.random().toString(16).slice(2) + Date.now().toString(16));
  try {
    const saved = localStorage.getItem("buried-player") || fresh();
    localStorage.setItem("buried-player", saved);
    return saved;
  } catch { return fresh(); }
}

export default function ({ data, parentElement: root, setTriggerValue }) {
  const $ = (id) => root.querySelector("#" + id);
  const game = root.querySelector(".game");
  if (!document.querySelector(`link[href="${FONTS}"]`)) {
    const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href: FONTS });
    document.head.append(link);
  }
  if (data.hello) { setTriggerValue("move", { type: "hello", player: playerId() }); return; }

  const v = data.view, playing = v.status === "guessing", over = v.status === "won" || v.status === "lost";
  const wrong = v.status === "won" ? v.guesses.length - 1 : v.guesses.length;
  const move = (type, text = "") => {
    game.classList.add("busy");
    for (const b of root.querySelectorAll("button")) b.disabled = true;
    if (type === "guess") { $("react").textContent = "Let me see...";  }
    setTriggerValue("move", { type, text });
  };
  game.classList.remove("busy");
  for (const b of root.querySelectorAll("button")) b.disabled = false;

  // tombstone: a hidden letter arrives as null, so the page never holds the answer early
  const letters = v.letters || [], before = game.dataset.letters ? JSON.parse(game.dataset.letters) : [];
  const same = before.length === letters.length && game.dataset.grave === String(v.clues[0]);
  const W = Math.min(42, 226 / Math.max(letters.length, 1)), x0 = 590 - (W * letters.length) / 2;
  $("name").innerHTML = letters.map((ch, i) => {
    if (ch === " ") return "";
    const x = x0 + W * i + W / 2, falls = ch !== null && same && before[i] === null;
    const text = ch === null ? "" : `<text x="${x}" y="372" text-anchor="middle" font-family="${SERIF}" font-size="${Math.min(46, W * 1.12)}" font-weight="700" fill="#3b2a4a">${"&#" + ch.toUpperCase().codePointAt(0) + ";"}</text>`;
    const dirt = ch === null || falls ? `<path class="dirt${falls ? " fall" : ""}" d="M${x - W * 0.52} 356q-3-20 ${W * 0.3}-22 ${W * 0.3}-9 ${W * 0.55} 1 ${W * 0.25} 6 ${W * 0.18} 24-2 20-${W * 0.4} 19-${W * 0.55} 3-${W * 0.63}-22z" fill="${i % 2 ? "#7d5140" : "#6b4432"}"/>` : "";
    return text + dirt;
  }).join("");
  game.dataset.letters = JSON.stringify(letters);
  game.dataset.grave = String(v.clues[0]);
  $("years").textContent = playing || over ? v.years : "";
  $("kind").textContent = playing && v.kind ? `${v.kind}, ${v.years}` : "";
  $("kind").hidden = !(playing && v.kind);
  $("candles").innerHTML = [0, 1, 2, 3, 4, 5].map((i) => {
    const x = 478 + i * 46, lit = i < 6 - wrong;
    return `<path d="M${x} 594v-36h16v36z" fill="#fff1e3"/><path d="M${x + 11} 594v-36h5v36z" fill="#dcb9a8"/>` + (lit
      ? `<path class="flame" style="animation-delay:-${i * 0.23}s" d="M${x + 8} 556c-9-7-6-15 0-24 6 9 9 17 0 24z" fill="#ffd9a0"/>`
      : `<path d="M${x + 8} 554c-5-9 6-12 0-22" fill="none" stroke="#dcb9c8" stroke-width="2.5"/>`);
  }).join("");

  // the gravedigger speaks
  const tries = v.guesses.length;
  const comment = v.reactions[tries - 1] || "", wrongLast = v.notice === `Not ${v.guesses[tries - 1]}.`;
  $("react").textContent = playing ? (v.notice ? v.notice + (wrongLast && comment ? " " + comment : "") : "Clue 1 of 6") : "";
  $("clue").textContent = playing ? v.clues[v.clues.length - 1]
    : v.status === "won" ? (tries === 1 ? "You found me on the very first guess!" : `You found me! It took you ${tries} guesses.`)
    : v.status === "lost" ? `Too late. I was ${v.answer.name}.`
    : v.status === "finished" ? "You solved all three levels. The graveyard bows to you."
    : "I haven't dug any more graves for this level yet.";
  $("form").hidden = $("row").hidden = !playing;
  $("left").textContent = `${v.guesses_left} ${v.guesses_left === 1 ? "guess" : "guesses"} left`;
  $("end").hidden = playing;
  $("endT").textContent = over ? "Cause of death: " + v.answer.cause.replace(/\.$/, "") : v.status === "finished" ? "All three levels solved" : "No graves left here";
  $("endP").textContent = over ? v.answer.story : v.status === "finished" ? "Play again to get companies you haven't seen." : "Come back later, or start again from level 1.";
  $("next").textContent = v.status === "won" ? (v.level < 3 ? "Next level" : "Finish") : v.status === "lost" ? "Try another grave" : "Play again";
  $("levels").innerHTML = ["Easy", "Medium", "Hard"].map((name, i) =>
    `<li class="${i + 1 === v.level ? "on" : ""}">Level ${i + 1}<small>${v.solved.includes(i + 1) ? "Solved" : name}</small></li>`).join("");
  $("logbox").hidden = !v.clues.length;
  $("log").replaceChildren(...v.clues.map((clue, i) => {
    const li = document.createElement("li");
    li.append(clue);
    if (v.guesses[i]) { const b = document.createElement("b"); b.textContent = `You guessed ${v.guesses[i]}`; li.append(b);
      if (v.reactions[i]) { const s = document.createElement("small"); s.textContent = v.reactions[i]; li.append(s); } }
    return li;
  }));

  $("form").onsubmit = (e) => {
    e.preventDefault();
    const text = $("guess").value.trim();
    if (!text || $("send").disabled) return;
    $("guess").value = "";
    move("guess", text);
  };
  $("give").onclick = () => move("give_up");
  $("next").onclick = () => move(over ? "carry_on" : "new_game");
}
