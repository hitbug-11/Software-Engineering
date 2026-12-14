// Forms work without JavaScript. Keep the password hidden after navigating back.
const reveal = document.querySelector(".reveal");
if (reveal) {
    const field = document.querySelector("#password");
    function setVisible(visible) {
        field.type = visible ? "text" : "password";
        reveal.setAttribute("aria-pressed", String(visible));
        reveal.setAttribute("aria-label", visible ? "隐藏密码" : "显示密码");
    }
    reveal.hidden = false;
    reveal.addEventListener("click", () => setVisible(field.type === "password"));
    window.addEventListener("pagehide", () => setVisible(false));
}

const times = Array.from(document.querySelectorAll('input[type="datetime-local"]'));
function validateTimes() {
    times.forEach((current, i) => {
        const prev = times[i - 1];
        current.setCustomValidity(prev && prev.value && current.value && current.value <= prev.value
            ? (i === 1 ? "工作开始时间应晚于申请截止时间" : "工作结束时间应晚于开始时间") : "");
    });
}
times.forEach(field => field.addEventListener("input", validateTimes));
validateTimes();

const expand = document.querySelector(".filters .expand");
if (expand) {
    const filters = expand.form;
    function fold(collapsed) {
        filters.classList.toggle("folded", collapsed);
        expand.setAttribute("aria-expanded", String(!collapsed));
        expand.textContent = collapsed ? "更多条件" : "收起条件";
    }
    expand.hidden = false;
    fold(!["location", "pay_unit", "id", "status"].some(key => filters.elements.namedItem(key)?.value));
    expand.addEventListener("click", () => fold(!filters.classList.contains("folded")));
    filters.addEventListener("invalid", () => fold(false), true);
}

const profile = document.querySelector(".profile-form");
if (profile) {
    const { phone, email } = profile.elements;
    function validateContacts() {
        phone.setCustomValidity(phone.value.trim() || email.value.trim()
            ? "" : "手机号和电子邮箱请至少填写一项");
    }
    [phone, email].forEach(field => field.addEventListener("input", validateContacts));
    validateContacts();
}
