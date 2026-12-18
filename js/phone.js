/* ============================================================
   КУЛЬТ ЦВЕТОВ — белорусский телефонный номер (+375)
   Маска ввода и проверка для всех полей телефона сайта и панели.
   ============================================================ */
(function (global) {
  'use strict';

  var PREFIX = '+375';
  var PLACEHOLDER = '+375 (29) 123-45-67';
  var PATTERN = '\\+375 \\(\\d{2}\\) \\d{3}-\\d{2}-\\d{2}';
  var TITLE = 'Введите белорусский номер в формате +375 (29) 123-45-67';
  var MAX_LEN = 19;
  var VALID_CODES = new Set(['15', '16', '17', '21', '22', '23', '25', '29', '33', '44']);

  function nationalDigits(value) {
    var digits = String(value == null ? '' : value).replace(/\D/g, '');
    if (digits.indexOf('375') === 0) {
      digits = digits.slice(3);
    } else if (digits.indexOf('80') === 0 && digits.length > 9) {
      digits = digits.slice(2);
    } else if (digits.indexOf('0') === 0) {
      digits = digits.replace(/^0+/, '');
    }
    if (digits.indexOf('80') === 0 && digits.length > 9) {
      digits = digits.slice(2);
    }
    if (digits.indexOf('0') === 0) {
      digits = digits.replace(/^0+/, '');
    }
    return digits.slice(0, 9);
  }

  function formatDigits(digits) {
    var d = String(digits || '').slice(0, 9);
    if (!d) return PREFIX + ' ';
    var out = PREFIX + ' (' + d.slice(0, 2);
    if (d.length >= 2) out += ')';
    if (d.length > 2) out += ' ' + d.slice(2, 5);
    if (d.length > 5) out += '-' + d.slice(5, 7);
    if (d.length > 7) out += '-' + d.slice(7, 9);
    return out;
  }

  function formatPhone(value) {
    var d = nationalDigits(value);
    return d ? formatDigits(d) : '';
  }

  function normalizePhone(value) {
    var d = nationalDigits(value);
    if (d.length !== 9 || !VALID_CODES.has(d.slice(0, 2))) return null;
    return PREFIX + ' ' + d.slice(0, 2) + ' ' + d.slice(2, 5) + '-' + d.slice(5, 7) + '-' + d.slice(7, 9);
  }

  function isValidPhone(value) {
    return Boolean(normalizePhone(value));
  }

  function setCaretToEnd(input) {
    try {
      var end = input.value.length;
      input.setSelectionRange(end, end);
    } catch (error) { /* some input types do not support selection */ }
  }

  function validatePhoneInput(input) {
    if (!input) return false;
    var raw = String(input.value || '').trim();
    var d = nationalDigits(raw);
    var message = '';
    if (!d) {
      if (input.required) message = 'Укажите номер телефона.';
    } else if (d.length !== 9) {
      message = 'Введите номер полностью: +375 (29) 123-45-67.';
    } else if (!VALID_CODES.has(d.slice(0, 2))) {
      message = 'Введите белорусский номер: код 25, 29, 33 или 44 (или городской код).';
    } else if (!/^\+375\s/.test(raw)) {
      message = TITLE;
    }
    input.setCustomValidity(message);
    return message === '';
  }

  function attach(input) {
    if (!input || input.dataset.phoneMaskBound === '1') return input;
    input.dataset.phoneMaskBound = '1';
    input.setAttribute('type', 'tel');
    input.setAttribute('inputmode', 'tel');
    input.setAttribute('autocomplete', 'tel');
    input.setAttribute('maxlength', String(MAX_LEN));
    input.setAttribute('placeholder', PLACEHOLDER);
    input.setAttribute('pattern', PATTERN);
    input.setAttribute('title', TITLE);

    var initial = String(input.value || '').trim();
    if (initial && normalizePhone(initial)) input.value = formatPhone(initial);

    input.addEventListener('focus', function () {
      if (input.readOnly) return;
      if (!nationalDigits(input.value)) input.value = PREFIX + ' ';
      setCaretToEnd(input);
    });

    input.addEventListener('keydown', function (event) {
      if (input.readOnly || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key === 'Backspace' || event.key === 'Delete') {
        event.preventDefault();
        var current = nationalDigits(input.value);
        if (!current) {
          input.value = PREFIX + ' ';
          setCaretToEnd(input);
          validatePhoneInput(input);
          return;
        }
        var next = event.key === 'Backspace' ? current.slice(0, -1) : current.slice(1);
        input.value = next ? formatDigits(next) : PREFIX + ' ';
        setCaretToEnd(input);
        validatePhoneInput(input);
        return;
      }
      if (event.key && event.key.length === 1 && !/[0-9]/.test(event.key)) {
        event.preventDefault();
      }
    });

    input.addEventListener('input', function () {
      if (input.readOnly) return;
      var digits = nationalDigits(input.value);
      input.value = formatDigits(digits);
      setCaretToEnd(input);
      validatePhoneInput(input);
    });

    input.addEventListener('blur', function () {
      if (input.readOnly) return;
      var digits = nationalDigits(input.value);
      if (!digits) {
        input.value = '';
        input.setCustomValidity('');
        return;
      }
      input.value = formatDigits(digits);
      validatePhoneInput(input);
    });

    input.addEventListener('change', function () {
      if (!input.readOnly) validatePhoneInput(input);
    });

    if (initial && !input.readOnly) validatePhoneInput(input);
    return input;
  }

  function attachAll(root) {
    var scope = root && typeof root.querySelectorAll === 'function' ? root : document;
    var inputs = scope.querySelectorAll('input[type="tel"], input[name="phone"], input[data-phone-mask]');
    Array.prototype.forEach.call(inputs, attach);
  }

  function setValue(input, value) {
    if (!input) return;
    var text = String(value == null ? '' : value).trim();
    if (!text) {
      input.value = '';
      input.setCustomValidity('');
      return;
    }
    input.value = normalizePhone(text) ? formatPhone(text) : text;
    validatePhoneInput(input);
  }

  global.KultPhone = {
    PREFIX: PREFIX,
    PLACEHOLDER: PLACEHOLDER,
    PATTERN: PATTERN,
    TITLE: TITLE,
    VALID_CODES: VALID_CODES,
    nationalDigits: nationalDigits,
    formatDigits: formatDigits,
    formatPhone: formatPhone,
    normalizePhone: normalizePhone,
    isValidPhone: isValidPhone,
    validate: validatePhoneInput,
    attach: attach,
    attachAll: attachAll,
    setValue: setValue
  };
})(typeof window !== 'undefined' ? window : this);
