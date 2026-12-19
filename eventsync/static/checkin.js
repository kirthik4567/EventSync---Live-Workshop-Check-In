(function () {
  var csrf = document.querySelector('meta[name="csrf-token"]').content;
  var codeEl = document.getElementById('code'), btn = document.getElementById('go'),
      out = document.getElementById('result'), sess = document.getElementById('session');

  function show(cls, msg) { out.className = 'result ' + cls; out.textContent = msg; }

  function submit() {
    var code = codeEl.value.trim();
    if (!code) { show('warn', 'Enter a code first.'); return; }
    btn.disabled = true;  // prevents accidental double-submit; server is idempotent anyway
    fetch('/api/checkin', {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
      body: JSON.stringify({ code: code, session_id: parseInt(sess.value, 10) })
    })
      .then(function (r) { return r.json().then(function (b) { return { s: r.status, b: b }; }); })
      .then(function (x) {
        if (x.b.ok && !x.b.duplicate) show('good', 'OK: ' + x.b.message);
        else if (x.b.ok) show('warn', 'Duplicate: ' + x.b.message);
        else show('bad', 'Rejected (' + x.b.result + '): ' + x.b.message);
        codeEl.value = ''; codeEl.focus();
      })
      .catch(function () { show('bad', 'Network error - safe to retry the same code (no double count).'); })
      .finally(function () { btn.disabled = false; });
  }
  btn.addEventListener('click', submit);
  codeEl.addEventListener('keydown', function (e) { if (e.key === 'Enter') submit(); });
})();
