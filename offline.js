window.MathJax = {
  tex: { inlineMath: [['\\(', '\\)']], displayMath: [['\\[', '\\]']] },
  svg: { fontCache: 'local' },
};

(function () {
  'use strict';

  var LANG_KEY = '3b1b-local-lang';
  var QUIZ_PREFIX = '3b1b-local-quiz-v1:';
  var FREE_PREFIX = '3b1b-local-free-v1:';

  function readStore(key, fallback) {
    try {
      var raw = window.localStorage.getItem(key);
      if (raw === null) return fallback;
      return JSON.parse(raw);
    } catch (err) {
      return fallback;
    }
  }

  function writeStore(key, value) {
    try {
      window.localStorage.setItem(key, JSON.stringify(value));
    } catch (err) {
      // Storage can be unavailable in restricted file:// contexts.
    }
  }

  function readString(key) {
    try {
      return window.localStorage.getItem(key);
    } catch (err) {
      return null;
    }
  }

  function writeString(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch (err) {
      // Ignore storage failures; the controls still work in memory.
    }
  }

  function setBilingual(el, zh, en) {
    if (!el) return;
    var z = el.querySelector('.local-zh');
    var e = el.querySelector('.local-en');
    if (!z || !e) {
      el.textContent = '';
      z = document.createElement('span');
      z.className = 'local-zh';
      e = document.createElement('span');
      e.className = 'local-en';
      el.appendChild(z);
      el.appendChild(e);
    }
    z.textContent = zh;
    e.textContent = en;
  }

  function initLanguage() {
    var allowed = ['zh', 'en', 'both'];
    var saved = readString(LANG_KEY);
    var current = allowed.indexOf(saved) >= 0 ? saved : 'zh';
    var buttons = Array.prototype.slice.call(document.querySelectorAll('[data-set-lang]'));

    function apply(lang) {
      document.documentElement.setAttribute('data-lang', lang);
      document.documentElement.lang = lang === 'en' ? 'en' : 'zh-CN';
      buttons.forEach(function (btn) {
        btn.setAttribute('aria-pressed', btn.getAttribute('data-set-lang') === lang ? 'true' : 'false');
      });
    }

    apply(current);
    buttons.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var lang = btn.getAttribute('data-set-lang');
        if (allowed.indexOf(lang) < 0) return;
        current = lang;
        writeString(LANG_KEY, lang);
        apply(lang);
      });
    });
  }

  function initQuiz(widget) {
    var qid = widget.getAttribute('data-quiz-id');
    if (!qid) return;
    var answer = parseInt(widget.getAttribute('data-answer'), 10);
    var radios = Array.prototype.slice.call(widget.querySelectorAll('input[type="radio"]'));
    var labels = Array.prototype.slice.call(widget.querySelectorAll('.local-quiz-option'));
    var button = widget.querySelector('[data-action="check"]');
    var status = widget.querySelector('.local-quiz-status');
    var explanation = widget.querySelector('.local-quiz-explanation');
    var hasExplanation = !!(explanation && explanation.childElementCount > 0);
    var key = QUIZ_PREFIX + qid;
    var stored = readStore(key, null);
    var state = { selected: null, status: 'unanswered' };

    if (stored && typeof stored === 'object') {
      var sel = parseInt(stored.selected, 10);
      if (sel >= 1 && sel <= radios.length) state.selected = sel;
      if (['unanswered', 'wrong', 'right'].indexOf(stored.status) >= 0) state.status = stored.status;
      if (state.selected === null || (state.status === 'right' && state.selected !== answer)) {
        state.status = 'unanswered';
      }
    }

    function save() {
      writeStore(key, state);
    }

    function labelForStatus() {
      if (state.status === 'right') return ['重做', 'Reset'];
      if (state.status === 'wrong') return ['再试一次', 'Try Again'];
      return ['检查', 'Check'];
    }

    function apply() {
      widget.setAttribute('data-state', state.status);
      var buttonText = labelForStatus();
      setBilingual(button, buttonText[0], buttonText[1]);
      if (state.status === 'right') {
        setBilingual(status, '回答正确！', 'Correct!');
      } else if (state.status === 'wrong') {
        setBilingual(status, '不太对……', 'Not quite...');
      } else {
        setBilingual(status, '它会是什么呢……', 'What could it be...');
      }

      radios.forEach(function (radio, index) {
        var value = index + 1;
        radio.checked = state.selected === value;
        radio.disabled = state.status === 'right';
      });
      labels.forEach(function (label, index) {
        var value = index + 1;
        label.classList.toggle('is-selected', state.selected === value);
        label.classList.toggle('is-correct', state.status === 'right' && value === answer);
      });

      var enableButton = state.selected !== null;
      button.disabled = !enableButton;
      button.setAttribute('aria-disabled', enableButton ? 'false' : 'true');
      if (explanation) {
        explanation.hidden = !(state.status === 'right' && hasExplanation);
      }
    }

    function shake() {
      widget.classList.remove('is-shaking');
      void widget.offsetWidth;
      widget.classList.add('is-shaking');
    }

    radios.forEach(function (radio, index) {
      radio.addEventListener('change', function () {
        if (!radio.checked || state.status === 'right') return;
        state.selected = index + 1;
        save();
        apply();
      });
    });

    button.addEventListener('click', function () {
      if (state.status === 'right') {
        state.status = 'unanswered';
        save();
        apply();
        return;
      }
      if (state.selected === null) return;
      if (state.selected === answer) {
        state.status = 'right';
      } else {
        if (state.status === 'wrong') shake();
        state.status = 'wrong';
      }
      save();
      apply();
    });

    apply();
  }

  function initFree(widget) {
    var fid = widget.getAttribute('data-free-id');
    if (!fid) return;
    var delay = parseInt(widget.getAttribute('data-delay'), 10);
    if (!(delay >= 0)) delay = 5000;
    var textarea = widget.querySelector('.local-free-input');
    var button = widget.querySelector('[data-action="reveal"]');
    var hint = widget.querySelector('.local-free-hint');
    var answer = widget.querySelector('.local-free-answer');
    var key = FREE_PREFIX + fid;
    var stored = readStore(key, null);
    var state = { draft: '', unlocked: false, revealed: false };
    var timer = null;

    if (stored && typeof stored === 'object') {
      state.draft = typeof stored.draft === 'string' ? stored.draft : '';
      state.unlocked = !!stored.unlocked;
      state.revealed = !!stored.revealed;
      if (state.revealed) state.unlocked = true;
    }

    function save() {
      writeStore(key, state);
    }

    function clearTimer() {
      if (timer !== null) {
        window.clearTimeout(timer);
        timer = null;
      }
    }

    function startThinkTimer() {
      if (state.unlocked || state.revealed || timer !== null) return;
      timer = window.setTimeout(function () {
        timer = null;
        if (state.unlocked || state.revealed) return;
        state.unlocked = true;
        save();
        apply();
      }, delay);
    }

    function resizeTextarea() {
      textarea.style.height = 'auto';
      if (textarea.scrollHeight > 0) textarea.style.height = (textarea.scrollHeight + 2) + 'px';
    }

    function apply() {
      if (textarea.value !== state.draft) textarea.value = state.draft;
      resizeTextarea();
      button.disabled = !(state.unlocked || state.revealed);
      button.setAttribute('aria-disabled', button.disabled ? 'true' : 'false');
      button.setAttribute('aria-expanded', state.revealed ? 'true' : 'false');
      if (state.revealed) {
        setBilingual(button, '隐藏答案', 'Hide');
        setBilingual(hint, '再次点击可隐藏参考答案。', 'Click again to hide the reference answer.');
      } else if (state.unlocked) {
        setBilingual(button, '显示答案', 'Reveal');
        setBilingual(hint, '已准备好，可以显示参考答案。', 'Ready: you can reveal the reference answer now.');
      } else {
        setBilingual(button, '显示答案', 'Reveal');
        setBilingual(hint, '先想一想，再显示参考答案。', 'Think for a moment before revealing the reference answer.');
      }
      if (answer) answer.hidden = !state.revealed;
    }

    textarea.addEventListener('focus', startThinkTimer);

    textarea.addEventListener('input', function () {
      state.draft = textarea.value;
      if (!state.unlocked) {
        state.unlocked = true;
        clearTimer();
      }
      save();
      apply();
    });

    button.addEventListener('click', function () {
      if (!(state.unlocked || state.revealed)) return;
      state.revealed = !state.revealed;
      if (state.revealed) state.unlocked = true;
      save();
      apply();
    });

    window.addEventListener('resize', resizeTextarea);
    apply();
  }

  function initInteractive() {
    initLanguage();
    Array.prototype.forEach.call(document.querySelectorAll('.local-quiz'), initQuiz);
    Array.prototype.forEach.call(document.querySelectorAll('.local-free'), initFree);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initInteractive);
  } else {
    initInteractive();
  }
})();
