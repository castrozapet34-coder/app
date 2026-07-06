document.addEventListener('click', function(event){
    const trigger = event.target.closest('.action-menu__trigger');
    if (trigger) {
        const menu = trigger.parentElement.closest('.action-menu');
        const expanded = trigger.getAttribute('aria-expanded') === 'true';
        document.querySelectorAll('.action-menu__trigger').forEach(btn => {
            btn.setAttribute('aria-expanded', 'false');
            btn.parentElement.querySelector('.action-menu__list')?.classList.remove('open');
        });
        if (!expanded) {
            const list = menu.querySelector('.action-menu__list');
            list.classList.add('open');
            trigger.setAttribute('aria-expanded', 'true');
        }
        return;
    }

    if (!event.target.closest('.action-menu')) {
        document.querySelectorAll('.action-menu__list.open').forEach(list => list.classList.remove('open'));
        document.querySelectorAll('.action-menu__trigger[aria-expanded="true"]').forEach(btn => btn.setAttribute('aria-expanded', 'false'));
    }
});
