"""Native QtWebEngine driver for LinkedIn automation (no CDP Browser context dependency)."""

from __future__ import annotations

import json
import random
import re
import threading
import time
from typing import Any

from inconnect import core as bot_linkedin

_DOM_HELPERS_JS = r"""
function __inconnectIsVisible(el) {
  if (!el) return false;
  const style = window.getComputedStyle(el);
  if (!style || style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') {
    return false;
  }
  const rect = el.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}

function __inconnectQueryAllDeep(root, selector) {
  const results = [];
  const visited = new Set();
  function walk(node) {
    if (!node || visited.has(node)) return;
    visited.add(node);
    try {
      if (node.querySelectorAll) {
        for (const match of node.querySelectorAll(selector)) {
          results.push(match);
        }
        for (const el of node.querySelectorAll('*')) {
          if (el.shadowRoot) walk(el.shadowRoot);
        }
      }
    } catch (_e) {}
  }
  walk(root || document);
  return results;
}

function __inconnectActiveModal() {
  const dialogs = __inconnectQueryAllDeep(document, "div[role='dialog'], .artdeco-modal, .send-invite");
  const visible = dialogs.filter(__inconnectIsVisible);
  if (visible.length > 0) return visible[visible.length - 1];
  return document.body;
}

function __inconnectTopScope() {
  const selectors = [
    'main section.artdeco-card',
    'main .pv-top-card',
    'main section',
    'main'
  ];
  for (const sel of selectors) {
    const el = document.querySelector(sel);
    if (__inconnectIsVisible(el)) return el;
  }
  return document.body;
}

function __inconnectClick(el) {
  if (!el) return false;
  try {
    el.scrollIntoView({ block: 'center', behavior: 'instant' });
  } catch (_e) {}
  try { el.focus(); } catch (_e) {}
  for (const type of ['pointerdown', 'mousedown', 'pointerup', 'mouseup']) {
    try {
      el.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, view: window }));
    } catch (_e) {}
  }
  el.click();
  return true;
}

function __inconnectFindButton(root, exactTexts, ariaSubstrings, excludeSubstrings, maxLeftRatio) {
  if (!root) return null;
  const nodes = __inconnectQueryAllDeep(root, 'button, a, [role="button"], [role="menuitem"]');
  const lowerExact = (exactTexts || []).map(s => s.toLowerCase());
  const lowerAria = (ariaSubstrings || []).map(s => s.toLowerCase());
  const lowerExclude = (excludeSubstrings || []).map(s => s.toLowerCase());
  const maxLeft = maxLeftRatio ? window.innerWidth * maxLeftRatio : Infinity;

  for (const el of nodes) {
    if (!__inconnectIsVisible(el)) continue;
    const rect = el.getBoundingClientRect();
    if (rect.left > maxLeft) continue;
    const txt = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim().toLowerCase();
    const aria = (el.getAttribute('aria-label') || '').replace(/\s+/g, ' ').trim().toLowerCase();
    if (lowerExclude.some(ex => txt.includes(ex) || aria.includes(ex))) continue;

    if (lowerExact.some(ex => txt === ex || txt.startsWith(ex + ' '))) {
      return el;
    }
    if (lowerAria.some(sub => aria.includes(sub))) {
      return el;
    }
  }
  return null;
}
"""


class QtWebViewDriver:
    """Ponte thread-safe entre o worker do InConnectEngine e a QWebEnginePage na thread principal Qt."""

    def __init__(self, web_page: Any) -> None:
        from PySide6.QtCore import QObject, Qt, QUrl, Signal, Slot

        class _Bridge(QObject):
            sig_get_url = Signal()
            sig_goto = Signal(str)
            sig_run_js = Signal(str)

            def __init__(self, page: Any) -> None:
                super().__init__()
                self._page = page
                self._url_event = threading.Event()
                self._url_value = ""
                self._nav_event = threading.Event()
                self._nav_ok = False
                self._waiting_nav = False
                self._js_event = threading.Event()
                self._js_value: Any = None

                self._page.loadFinished.connect(self._on_load_finished)
                self.sig_get_url.connect(self._do_get_url, Qt.ConnectionType.QueuedConnection)
                self.sig_goto.connect(self._do_goto, Qt.ConnectionType.QueuedConnection)
                self.sig_run_js.connect(self._do_run_js, Qt.ConnectionType.QueuedConnection)

            @Slot()
            def _do_get_url(self) -> None:
                self._url_value = self._page.url().toString()
                self._url_event.set()

            @Slot(str)
            def _do_goto(self, url: str) -> None:
                self._waiting_nav = True
                self._nav_ok = False
                self._page.setUrl(QUrl(url))

            @Slot(bool)
            def _on_load_finished(self, ok: bool) -> None:
                if self._waiting_nav:
                    self._waiting_nav = False
                    self._nav_ok = bool(ok)
                    self._nav_event.set()

            @Slot(str)
            def _do_run_js(self, script: str) -> None:
                def _cb(result: Any) -> None:
                    self._js_value = result
                    self._js_event.set()

                self._page.runJavaScript(script, _cb)

        self._call_lock = threading.Lock()
        self._bridge = _Bridge(web_page)

    def get_url(self, timeout: float = 5.0) -> str:
        with self._call_lock:
            self._bridge._url_event.clear()
            self._bridge.sig_get_url.emit()
            if not self._bridge._url_event.wait(timeout=timeout):
                return ""
            return self._bridge._url_value

    def goto(self, url: str, timeout: float = 30.0) -> bool:
        with self._call_lock:
            self._bridge._nav_event.clear()
            self._bridge.sig_goto.emit(url)
            self._bridge._nav_event.wait(timeout=timeout)
            return self._bridge._nav_ok

    def run_js(self, script: str, timeout: float = 10.0) -> Any:
        with self._call_lock:
            self._bridge._js_event.clear()
            self._bridge._js_value = None
            self._bridge.sig_run_js.emit(script)
            if not self._bridge._js_event.wait(timeout=timeout):
                raise TimeoutError("Tempo limite ao executar script no WebView do LinkedIn.")
            return self._bridge._js_value


def verificar_bloqueio_webview(driver: Any) -> str | None:
    """Detecta redirecionamento para login, checkpoint ou limite semanal no WebView."""
    url_atual = (driver.get_url() or "").lower()
    if any(
        termo in url_atual
        for termo in ("/login", "/uas/login", "/checkpoint/", "/authwall", "challenge")
    ):
        return f"Redirecionado para verificação/login ({url_atual})."

    sinais_texto = [
        "weekly invitation limit",
        "limite semanal de convites",
        "security verification",
        "verificação de segurança",
        "let's do a quick security check",
        "vamos fazer uma rápida verificação de segurança",
    ]
    try:
        corpo = str(
            driver.run_js("(document.body && document.body.innerText ? document.body.innerText : '').toLowerCase()")
            or ""
        )
    except Exception:
        corpo = ""

    for sinal in sinais_texto:
        if sinal in corpo:
            return f"Sinal de bloqueio ou limite detectado na página: '{sinal}'."
    return None


def extrair_contexto_perfil_webview(driver: Any) -> str:
    """Extrai o headline/cargo visível no perfil do LinkedIn dentro do WebView."""
    js = (
        "(function(){"
        + _DOM_HELPERS_JS
        + """
        const selectors = [
          'main section .text-body-medium.break-words',
          'main section [data-generated-suggestion-target]',
          '.pv-text-details__left-panel .text-body-medium',
          'main section h2'
        ];
        for (const sel of selectors) {
          const el = document.querySelector(sel);
          if (__inconnectIsVisible(el)) {
            const t = (el.innerText || '').replace(/\\s+/g, ' ').trim();
            if (t.length >= 3 && t.length <= 220) return t.slice(0, 200);
          }
        }
        const meta = document.querySelector("meta[name='description']");
        if (meta && meta.content) {
          return String(meta.content).replace(/\\s+/g, ' ').trim().slice(0, 200);
        }
        return '';
        })()
        """
    )
    try:
        texto = str(driver.run_js(js) or "")
        return re.sub(r"\s+", " ", texto).strip()[:200]
    except Exception:
        return ""


def tentar_conectar_webview(
    driver: Any,
    nome: str,
    enviar_nota: bool,
    template: str,
    nota_customizada: str | None = None,
    permitir_fallback_sem_nota: bool = False,
) -> tuple[str, bool, str]:
    """Executa o fluxo completo de conexão no perfil aberto no QWebEngineView."""
    bloqueio = verificar_bloqueio_webview(driver)
    if bloqueio:
        raise bot_linkedin.SecurityOrLimitStopError(bloqueio)

    # 1. Inspeciona topo do perfil: Pendente / Conectar direto / Mais / Mensagem
    step1_js = (
        "(function(){"
        + _DOM_HELPERS_JS
        + """
        const scope = __inconnectTopScope();
        const pending = __inconnectFindButton(scope, ['Pendente', 'Pending'], ['pendente', 'pending'], [], 0.68);
        if (pending) return 'pending';

        const customInvite = __inconnectQueryAllDeep(document.querySelector('main') || document.body, "a[href*='/preload/custom-invite/']").find(el => __inconnectIsVisible(el) && el.getBoundingClientRect().left <= window.innerWidth * 0.68);
        if (customInvite) {
          __inconnectClick(customInvite);
          return 'clicked_connect';
        }

        const connectBtn = __inconnectFindButton(
          scope,
          ['Conectar', 'Connect'],
          ['conectar', 'connect'],
          ['desconectar', 'disconnect'],
          0.68
        );
        if (connectBtn) {
          __inconnectClick(connectBtn);
          return 'clicked_connect';
        }

        const moreBtn = __inconnectFindButton(
          scope,
          ['Mais', 'More'],
          ['mais ações', 'more actions'],
          [],
          0.68
        );
        if (moreBtn) {
          __inconnectClick(moreBtn);
          return 'clicked_more';
        }

        const msgBtn = __inconnectFindButton(scope, ['Enviar mensagem', 'Message'], ['enviar mensagem', 'message'], [], 0.68);
        if (msgBtn) return 'message_only';
        return 'unavailable';
        })()
        """
    )

    acao = str(driver.run_js(step1_js) or "unavailable")
    if acao == "pending":
        return (
            bot_linkedin.STATUS_ALREADY_CONNECTED_OR_PENDING,
            enviar_nota,
            "Convite já estava pendente",
        )

    if acao == "clicked_more":
        time.sleep(random.uniform(1.0, 2.0))
        dropdown_js = (
            "(function(){"
            + _DOM_HELPERS_JS
            + """
            const containers = Array.from(document.querySelectorAll("div[role='menu'], div.artdeco-dropdown__content"));
            for (const c of containers) {
              if (!__inconnectIsVisible(c)) continue;
              const item = __inconnectFindButton(
                c,
                ['Conectar', 'Connect'],
                ['conectar', 'connect'],
                ['desconectar', 'disconnect']
              );
              if (item) {
                __inconnectClick(item);
                return 'clicked_connect';
              }
            }
            const scope = __inconnectTopScope();
            const msgBtn = __inconnectFindButton(scope, ['Enviar mensagem', 'Message'], ['enviar mensagem', 'message'], []);
            return msgBtn ? 'message_only' : 'unavailable';
            })()
            """
        )
        acao = str(driver.run_js(dropdown_js) or "unavailable")

    if acao == "message_only":
        return (
            bot_linkedin.STATUS_ALREADY_CONNECTED_OR_PENDING,
            enviar_nota,
            "Perfil provavelmente já conectado ou sem opção de conexão",
        )
    if acao != "clicked_connect":
        return (
            bot_linkedin.STATUS_UNAVAILABLE,
            enviar_nota,
            "Botão Conectar não encontrado no topo do perfil",
        )

    time.sleep(random.uniform(1.5, 2.8))
    bloqueio_pos = verificar_bloqueio_webview(driver)
    if bloqueio_pos:
        raise bot_linkedin.SecurityOrLimitStopError(bloqueio_pos)

    manter_nota = enviar_nota
    if enviar_nota:
        open_note_js = (
            "(function(){"
            + _DOM_HELPERS_JS
            + """
            const modal = __inconnectActiveModal();
            const existingTa = __inconnectQueryAllDeep(modal, "textarea[name='message'], textarea#custom-message").find(__inconnectIsVisible);
            if (existingTa) return true;
            const btn = __inconnectFindButton(modal, ['Adicionar nota', 'Add a note'], ['adicionar nota', 'add a note'], []);
            if (btn && !btn.disabled && btn.getAttribute('aria-disabled') !== 'true') {
              __inconnectClick(btn);
              return true;
            }
            return false;
            })()
            """
        )
        abriu_nota = bool(driver.run_js(open_note_js))
        if abriu_nota:
            time.sleep(random.uniform(1.0, 1.8))
            aviso = verificar_bloqueio_webview(driver)
            if aviso:
                raise bot_linkedin.SecurityOrLimitStopError(aviso)

            mensagem = (
                nota_customizada.strip()[:300]
                if nota_customizada and nota_customizada.strip()
                else bot_linkedin.montar_mensagem(nome, template)
            )
            msg_json = json.dumps(mensagem, ensure_ascii=False)
            fill_js = (
                "(function(){"
                + _DOM_HELPERS_JS
                + f"""
                const modal = __inconnectActiveModal();
                const ta = __inconnectQueryAllDeep(modal, "textarea[name='message'], textarea#custom-message").find(__inconnectIsVisible);
                if (!ta) return false;
                let text = {msg_json};
                const maxLen = (ta.maxLength && ta.maxLength > 0) ? ta.maxLength : 300;
                if (text.length > maxLen) {{
                  text = text.slice(0, Math.max(1, maxLen - 3)).trimEnd() + '...';
                }}
                ta.focus();
                const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
                setter.call(ta, text);
                ta.dispatchEvent(new InputEvent('input', {{ bubbles: true, data: text, inputType: 'insertText' }}));
                ta.dispatchEvent(new Event('change', {{ bubbles: true }}));
                ta.dispatchEvent(new KeyboardEvent('keyup', {{ bubbles: true, key: ' ' }}));
                return true;
                }})()
                """
            )
            if bool(driver.run_js(fill_js)):
                time.sleep(random.uniform(1.2, 2.2))
                send_note_js = (
                    "(function(){"
                    + _DOM_HELPERS_JS
                    + """
                    const modal = __inconnectActiveModal();
                    const btn = __inconnectFindButton(
                      modal,
                      ['Enviar', 'Send'],
                      ['enviar convite', 'send invitation'],
                      ['sem nota', 'without a note']
                    );
                    if (btn && !btn.disabled && btn.getAttribute('aria-disabled') !== 'true') {
                      __inconnectClick(btn);
                      return true;
                    }
                    return false;
                    })()
                    """
                )
                if bool(driver.run_js(send_note_js)):
                    return bot_linkedin.STATUS_SENT_WITH_NOTE, True, "Convite enviado com nota"
            manter_nota = False
        else:
            manter_nota = False

        if not permitir_fallback_sem_nota:
            dismiss_js = (
                "(function(){"
                + _DOM_HELPERS_JS
                + """
                const modal = __inconnectActiveModal();
                const closeBtn = __inconnectFindButton(modal, ['Fechar', 'Dismiss', 'Cancelar', 'Cancel'], ['fechar', 'dismiss'], []);
                if (closeBtn) __inconnectClick(closeBtn);
                return true;
                })()
                """
            )
            try:
                driver.run_js(dismiss_js)
            except Exception:
                pass
            return (
                bot_linkedin.STATUS_UNAVAILABLE,
                False,
                "Nota personalizada indisponível (limite mensal do LinkedIn ou modal bloqueado) e fallback sem nota está desligado",
            )

    send_no_note_js = (
        "(function(){"
        + _DOM_HELPERS_JS
        + """
        const modal = __inconnectActiveModal();
        const btn = __inconnectFindButton(
          modal,
          ['Enviar sem nota', 'Send without a note'],
          ['enviar sem nota', 'send without a note'],
          []
        );
        if (btn && !btn.disabled && btn.getAttribute('aria-disabled') !== 'true') {
          __inconnectClick(btn);
          return true;
        }
        return false;
        })()
        """
    )
    if bool(driver.run_js(send_no_note_js)):
        detalhe = (
            "Convite enviado sem nota (fallback automático)"
            if enviar_nota and not manter_nota
            else "Convite enviado sem nota"
        )
        return bot_linkedin.STATUS_SENT_WITHOUT_NOTE, manter_nota, detalhe

    return (
        bot_linkedin.STATUS_UNAVAILABLE,
        manter_nota,
        "Modal de convite não apresentou botão de envio",
    )
