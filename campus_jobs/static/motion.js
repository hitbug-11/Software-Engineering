// Motion is decorative. Browsers without JavaScript keep a complete static layout.
(() => {
    const root = document.documentElement;
    const control = document.querySelector(".motion-switch");
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
    const key = "campus-jobs.motion";
    let enabled = true;

    function update() {
        const active = enabled && !reduce.matches;
        root.classList.toggle("motion", active);
        root.classList.toggle("motion-paused", document.hidden);
        control.hidden = reduce.matches;
        control.setAttribute("aria-pressed", String(active));
        control.title = active ? "关闭页面动效" : "开启页面动效";
    }
    function restore() {
        try {
            enabled = localStorage.getItem(key) !== "off";
        } catch { /* A private browser may not provide storage. */ }
        update();
    }
    control.addEventListener("click", () => {
        enabled = !enabled;
        try {
            localStorage.setItem(key, enabled ? "on" : "off");
        } catch { /* Keep the choice on this page. */ }
        update();
    });
    reduce.addEventListener("change", update);
    document.addEventListener("visibilitychange", update);
    window.addEventListener("pageshow", restore);
    window.addEventListener("storage", event => {
        if (event.key === key || event.key === null) restore();
    });
    restore();
})();
