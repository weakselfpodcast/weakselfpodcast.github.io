(() => {
    const actions = document.querySelector('.fs-archive__actions');
    const link = actions?.querySelector('.fs-archive__rss');
    if (!link) return;
    const status = actions.querySelector('[role="status"]');
    let reset;

    link.addEventListener('click', async (event) => {
        // Keep the feed URL usable via the native link menu and modified clicks.
        if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();

        let copied = false;
        try {
            await navigator.clipboard.writeText(link.href);
            copied = true;
        } catch {
            // The link still offers manual copying when clipboard access is unavailable.
        }

        window.clearTimeout(reset);
        actions.classList.toggle('is-copied', copied);
        status.textContent = copied ? '已複製 RSS 網址' : '無法自動複製，請長按或按右鍵複製連結。';
        reset = window.setTimeout(() => {
            status.textContent = '';
            actions.classList.remove('is-copied');
        }, copied ? 1500 : 5000);
    });
})();
