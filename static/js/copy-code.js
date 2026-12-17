// Adds a "copy" button to the top right of every multi-line code block.
// Buttons are created here rather than in the HTML, so with JavaScript
// blocked the page just has plain code blocks and no dead buttons.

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
        button.textContent = 'copy';
        button.setAttribute('aria-label', 'Copy code to clipboard');
        wrapper.appendChild(button);

        let timer;
        button.addEventListener('click', () => {
            copyText(text).then(
                () => { button.textContent = 'copied'; },
                () => { button.textContent = 'failed'; }
            );
            clearTimeout(timer);
            timer = setTimeout(() => { button.textContent = 'copy'; }, 1500);
        });
    }
});
