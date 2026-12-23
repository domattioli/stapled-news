'use strict';

const inputs = [...document.querySelectorAll('input[name="mode"]')];
const status = document.getElementById('status');

chrome.storage.sync.get({ mode: 'flag' }).then(({ mode }) => {
  (inputs.find((input) => input.value === mode) || inputs[0]).checked = true;
});

for (const input of inputs) {
  input.addEventListener('change', () => {
    chrome.storage.sync.set({ mode: input.value }).then(
      () => { status.textContent = 'Saved.'; },
      () => { status.textContent = 'Not saved. Try again.'; }
    );
  });
}
