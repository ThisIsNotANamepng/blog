// Adds a "copy" button to the top right of every multi-line code block.
// Buttons are created here rather than in the HTML, so with JavaScript
// blocked the page just has plain code blocks and no dead buttons.

// Two overlapping sheets for "copy", a check mark once it's copied, a cross if it failed.
// They use currentColor, so the CSS sets their color.
const ICONS = {
    copy: '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="5.5" y="5.5" width="8" height="9" /><path d="M10.5 3.5v-2h-8v9h2" /></svg>',
    copied: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 8.5l3.5 3.5 7.5-8" /></svg>',
    failed: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 3.5l9 9M12.5 3.5l-9 9" /></svg>',
};

function setState(button, state) {
    button.innerHTML = ICONS[state];
    const labels = { copy: 'Copy code to clipboard', copied: 'Copied', failed: 'Copy failed' };
    button.setAttribute('aria-label', labels[state]);
    button.title = labels[state];
}

function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
        return navigator.clipboard.writeText(text);
    }

    // Fallback for plain http, where the clipboard API isn't available
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand('copy');
    area.remove();
    return ok ? Promise.resolve() : Promise.reject();
}

document.addEventListener('DOMContentLoaded', () => {
    for (const pre of document.querySelectorAll('main pre')) {
        const code = pre.querySelector('code') || pre;
        const text = code.innerText.replace(/\n$/, '');

        if (!text.includes('\n')) {
            continue;
        }

        // The wrapper holds the button so it stays put when the code scrolls sideways
        const wrapper = document.createElement('div');
        wrapper.className = 'code-block';
        pre.parentNode.insertBefore(wrapper, pre);
        wrapper.appendChild(pre);

        const button = document.createElement('button');
        button.className = 'copy-button';
        button.type = 'button';
        setState(button, 'copy');
        wrapper.appendChild(button);

        let timer;
        button.addEventListener('click', () => {
            copyText(text).then(
                () => setState(button, 'copied'),
                () => setState(button, 'failed')
            );
            clearTimeout(timer);
            timer = setTimeout(() => setState(button, 'copy'), 1500);
        });
    }
});
