/* dialog.js — replaces the browser's own alert() / confirm() boxes.
 *
 * Chrome's native dialogs carry the page's URL and a "localhost says" heading,
 * cannot be styled, and block the whole tab.  These read as part of the app and
 * return a Promise, so callers await them instead of relying on a blocking call:
 *
 *     await Dlg.alert('Export failed');
 *     if (!await Dlg.confirm('Delete this?', {danger: true})) return;
 *
 * Messages are set as text, never as HTML — several callers interpolate server
 * error strings and merchant names straight into the message.  Line breaks in
 * them still show, via white-space: pre-line.
 */
(function () {
  if (window.Dlg) return;

  var CSS = `
.dlg-mask{position:fixed;inset:0;background:rgba(24,24,27,.5);display:flex;align-items:center;
  justify-content:center;z-index:9999;padding:20px;opacity:0;transition:opacity .13s}
.dlg-mask.in{opacity:1}
.dlg-box{background:var(--wh,#fff);border-radius:10px;width:100%;max-width:400px;
  box-shadow:0 18px 50px rgba(0,0,0,.26);transform:translateY(6px) scale(.985);
  transition:transform .13s;overflow:hidden}
.dlg-mask.in .dlg-box{transform:none}
.dlg-head{padding:17px 20px 0;font-size:15px;font-weight:700;color:var(--dk,#18181b)}
.dlg-body{padding:9px 20px 18px;font-size:13px;line-height:1.6;color:var(--gy,#71717a);
  white-space:pre-line;word-break:break-word}
.dlg-foot{display:flex;justify-content:flex-end;gap:8px;padding:13px 20px;
  background:var(--bg,#fafafa);border-top:1px solid var(--bd,#e4e4e7)}
.dlg-foot button{font-family:inherit;font-size:12.5px;font-weight:600;padding:8px 17px;
  border-radius:6px;cursor:pointer;border:1px solid transparent;transition:filter .12s}
.dlg-foot button:hover{filter:brightness(.94)}
.dlg-c{background:var(--wh,#fff);border-color:var(--bd,#e4e4e7);color:var(--dk,#18181b)}
.dlg-o{background:var(--or,#f60);color:#fff}
.dlg-o.danger{background:var(--re,#dc2626)}
@media(max-width:480px){.dlg-box{max-width:none}}`;

  function styles() {
    if (document.getElementById('dlg-css')) return;
    var e = document.createElement('style');
    e.id = 'dlg-css'; e.textContent = CSS;
    document.head.appendChild(e);
  }

  function open(msg, o) {
    o = o || {};
    styles();
    return new Promise(function (resolve) {
      var mask = document.createElement('div');
      mask.className = 'dlg-mask';

      var box  = document.createElement('div');
      box.className = 'dlg-box';
      box.setAttribute('role', 'alertdialog');

      if (o.title) {
        var h = document.createElement('div');
        h.className = 'dlg-head'; h.textContent = o.title;
        box.appendChild(h);
      }
      var b = document.createElement('div');
      b.className = 'dlg-body'; b.textContent = msg == null ? '' : String(msg);
      box.appendChild(b);

      var foot = document.createElement('div');
      foot.className = 'dlg-foot';

      // Whatever had focus before — restored on close, so keyboard users are not
      // dumped at the top of the page every time a dialog comes and goes.
      var prev = document.activeElement;
      var done = false;
      function close(val) {
        if (done) return;
        done = true;
        mask.classList.remove('in');
        document.removeEventListener('keydown', onKey, true);
        setTimeout(function () {
          mask.remove();
          if (prev && prev.focus) { try { prev.focus(); } catch (e) {} }
          resolve(val);
        }, 130);
      }
      function onKey(e) {
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(o.ask ? false : undefined); }
        else if (e.key === 'Enter' && document.activeElement !== cancel) {
          e.preventDefault(); e.stopPropagation(); close(o.ask ? true : undefined);
        }
      }

      var cancel = null;
      if (o.ask) {
        cancel = document.createElement('button');
        cancel.className = 'dlg-c';
        cancel.textContent = o.cancelText || 'Cancel';
        cancel.onclick = function () { close(false); };
        foot.appendChild(cancel);
      }
      var ok = document.createElement('button');
      ok.className = 'dlg-o' + (o.danger ? ' danger' : '');
      ok.textContent = o.okText || (o.ask ? 'Confirm' : 'OK');
      ok.onclick = function () { close(o.ask ? true : undefined); };
      foot.appendChild(ok);

      box.appendChild(foot);
      mask.appendChild(box);
      // Clicking outside is a cancel, never a confirm.
      mask.onclick = function (e) { if (e.target === mask) close(o.ask ? false : undefined); };
      document.body.appendChild(mask);
      document.addEventListener('keydown', onKey, true);

      requestAnimationFrame(function () {
        mask.classList.add('in');
        // A destructive dialog opens on Cancel, so Enter or a stray double-click
        // on the button that opened it cannot confirm the deletion.
        ((o.danger && cancel) ? cancel : ok).focus();
      });
    });
  }

  window.Dlg = {
    alert  : function (msg, o) { return open(msg, Object.assign({title: 'Notice'}, o, {ask: false})); },
    confirm: function (msg, o) { return open(msg, Object.assign({title: 'Please confirm'}, o, {ask: true})); },
  };
})();
