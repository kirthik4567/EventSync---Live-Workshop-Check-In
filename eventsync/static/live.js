// Live view: polls /api/summary every 3s. Shows last successful update and a stale/disconnected warning.
(function () {
  // countdown for participant codes
  document.querySelectorAll('.countdown').forEach(function (el) {
    var end = new Date(el.dataset.expires).getTime();
    function tick() {
      var s = Math.max(0, Math.round((end - Date.now()) / 1000));
      el.textContent = s > 0 ? s + 's' : 'expired';
    }
    tick(); setInterval(tick, 1000);
  });

  var table = document.getElementById('live-table');
  if (!table) return;
  var status = document.getElementById('status');
  var lastOk = null, POLL_MS = 3000;

  function render(data) {
    var tb = table.querySelector('tbody');
    tb.innerHTML = '';
    if (!data.sessions.length) {
      var tr = tb.insertRow(), td = tr.insertCell();
      td.colSpan = 7; td.className = 'empty'; td.textContent = 'No sessions match.';
    }
    data.sessions.forEach(function (r) {
      var tr = tb.insertRow();
      [r.event, r.title, r.starts_at, r.registered, r.checked_in, r.capacity, r.remaining]
        .forEach(function (v) { tr.insertCell().textContent = v; });  // textContent = XSS-safe
    });
    document.getElementById('total').textContent = data.total_checked_in;
  }

  function setStatus(ok, msg) {
    status.className = 'status ' + (ok ? 'live' : 'stale');
    status.textContent = msg;
    table.classList.toggle('stale', !ok);
  }

  function poll() {
    var p = new URLSearchParams();
    if (table.dataset.event) p.set('event_id', table.dataset.event);
    if (table.dataset.q) p.set('q', table.dataset.q);
    fetch('/api/summary?' + p.toString(), { credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (d) {
        lastOk = d.server_time; render(d);
        setStatus(true, 'Live - last successful update at ' + lastOk + ' UTC');
      })
      .catch(function () {
        setStatus(false, 'DISCONNECTED - showing stale data' +
          (lastOk ? ' (last update ' + lastOk + ' UTC)' : '') + '. Retrying...');
      });
  }
  poll(); setInterval(poll, POLL_MS);
})();
