// Builds the page for the pressed action button.
// Each button has a data-view name; the matching <template id="view-NAME"> is copied into #panel.
(function () {
  "use strict";

  var bar = document.querySelector(".action-bar");
  var panel = document.getElementById("panel");
  if (!bar || !panel) return;

  var buttons = Array.prototype.slice.call(bar.querySelectorAll("button[data-view]"));

  // When a user (or SKU) is chosen, fill the related fields from that option's data attributes.
  function wire(form) {
    var select = form.querySelector(".user-select");
    if (!select) return;

    function fill() {
      var option = select.options[select.selectedIndex];
      if (!option) return;
      form.querySelectorAll("[data-fill]").forEach(function (field) {
        var value = option.dataset[field.dataset.fill];
        if (value !== undefined) field.value = value;
      });
      form.querySelectorAll("[data-max]").forEach(function (field) {
        var value = option.dataset[field.dataset.max];
        if (value !== undefined) field.max = value;
      });
    }

    select.addEventListener("change", fill);
    fill();
  }

  // Times arrive in UTC inside <time datetime="...Z" data-local="date|datetime">.
  // Show them in the viewer's own time zone; the UTC text stays if this can't run.
  function pad(n) { return String(n).padStart(2, "0"); }

  function localise(root) {
    root.querySelectorAll("time[data-local]").forEach(function (el) {
      var moment = new Date(el.getAttribute("datetime"));
      if (isNaN(moment.getTime())) return;
      var date = moment.getFullYear() + "-" + pad(moment.getMonth() + 1) + "-" + pad(moment.getDate());
      el.textContent = el.dataset.local === "date"
        ? date
        : date + " " + pad(moment.getHours()) + ":" + pad(moment.getMinutes());
      el.title = "Your local time (" + Intl.DateTimeFormat().resolvedOptions().timeZone + "). UTC: " + el.getAttribute("datetime");
    });
  }

  function show(view) {
    var template = document.getElementById("view-" + view);
    if (!template) return;

    // Buttons are exclusive: only the active one stays pressed in.
    buttons.forEach(function (button) {
      button.setAttribute("aria-pressed", String(button.dataset.view === view));
    });

    panel.replaceChildren(template.content.cloneNode(true));
    localise(panel);
    panel.querySelectorAll("form").forEach(function (form) {
      wire(form);
      // Stop double submits.
      form.addEventListener("submit", function () {
        setTimeout(function () {
          var submit = form.querySelector("button[type=submit]");
          if (submit) submit.disabled = true;
        }, 0);
      });
    });

    history.replaceState(null, "", "#" + view); // survives the redirect after a form post
  }

  bar.addEventListener("click", function (event) {
    var button = event.target.closest("button[data-view]");
    if (button) show(button.dataset.view);
  });

  var wanted = window.location.hash.slice(1);
  var known = buttons.some(function (button) { return button.dataset.view === wanted; });
  if (buttons.length) show(known ? wanted : buttons[0].dataset.view);
})();
