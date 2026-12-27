// Renders the home page cards from data/posts.json.
// Only textContent is used, so post text can never inject HTML.
(function () {
  "use strict";

  var CATEGORIES = {
    "markets": "Markets & Trading",
    "crypto-defi": "Crypto & DeFi",
    "guides-data": "Guides & Data",
    "log": "Log"
  };
  var KINDS = {
    article: "Artículo", book: "Libro", thread: "X · Thread",
    note: "Nota", guide: "Guía", dataset: "Dataset"
  };

  var list = document.getElementById("posts");
  var threads = document.getElementById("threads");
  var filters = document.getElementById("filters");
  var all = [];

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function formatDate(iso) {
    return iso ? iso.split("-").reverse().join("/") : "";
  }

  function card(post) {
    var item = el("article", "card");
    item.appendChild(el("h3", "", post.title));
    var meta = [formatDate(post.date), CATEGORIES[post.category]].filter(Boolean).join(" · ");
    item.appendChild(el("div", "meta", meta));

    var labels = el("div", "labels");
    if (post.assisted) labels.appendChild(el("span", "label", "Borrador asistido"));
    if (post.verification === "verified") labels.appendChild(el("span", "label ok", "Fuente verificada"));
    if (post.verification === "unverified") labels.appendChild(el("span", "label", "Fuentes sin verificar"));
    if (labels.childNodes.length) item.appendChild(labels);

    item.appendChild(el("p", post.kind === "thread" ? "pre" : "", post.summary));

    var external = post.url.indexOf("https://") === 0;
    var link = el("a", "cta-link", post.kind === "thread" ? "Ver en X →" : "Leer →");
    link.href = post.url;
    if (external) { link.target = "_blank"; link.rel = "noopener"; }
    item.appendChild(link);

    var tag = el("div", "tag");
    tag.appendChild(el("span", "", KINDS[post.kind]));
    item.appendChild(tag);
    return item;
  }

  function fill(container, posts, emptyText) {
    container.textContent = "";
    if (!posts.length) {
      container.appendChild(el("p", "empty", emptyText));
      return;
    }
    posts.forEach(function (post) { container.appendChild(card(post)); });
  }

  function show(category) {
    var posts = all.filter(function (p) {
      return p.kind !== "thread" && (category === "all" || p.category === category);
    });
    fill(list, posts, "Todavía no hay publicaciones en esta categoría.");
    Array.prototype.forEach.call(filters.children, function (button) {
      button.setAttribute("aria-pressed", String(button.dataset.category === category));
    });
  }

  filters.addEventListener("click", function (event) {
    var button = event.target.closest("button");
    if (button) show(button.dataset.category);
  });

  fetch("data/posts.json", { cache: "no-cache" })
    .then(function (response) {
      if (!response.ok) throw new Error("HTTP " + response.status);
      return response.json();
    })
    .then(function (data) {
      // Newest first; undated entries go last.
      all = data.posts.slice().sort(function (a, b) {
        return (b.date || "").localeCompare(a.date || "");
      });
      show("all");
      fill(threads, all.filter(function (p) { return p.kind === "thread"; }), "Todavía no hay hilos publicados.");
    })
    .catch(function () {
      var message = "No se pudieron cargar las publicaciones. Recarga la página.";
      fill(list, [], message);
      fill(threads, [], message);
    });
})();
