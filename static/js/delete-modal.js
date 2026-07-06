document.addEventListener('DOMContentLoaded', function(){
    const modal = document.getElementById('deleteModal');
    const modalText = document.getElementById('deleteModalText');
    const confirmBtn = document.getElementById('deleteConfirmBtn');
    const cancelBtn = document.getElementById('deleteCancelBtn');
    const openButtons = document.querySelectorAll('.show-delete-modal');

    let currentAction = null;

    openButtons.forEach(btn => {
        btn.addEventListener('click', function(){
            const action = this.dataset.action;
            const label = this.dataset.label || 'Eliminar';
            const name = this.dataset.name || '';
            const nameText = name ? ` ${name}` : '';
            modalText.textContent = `${label}${nameText}?`;
            currentAction = action;
            modal.classList.add('open');
        });
    });

    cancelBtn && cancelBtn.addEventListener('click', function(){
        modal.classList.remove('open');
        currentAction = null;
    });

    confirmBtn && confirmBtn.addEventListener('click', function(){
        if (!currentAction) return;
        // create a form and post to the action
        const form = document.createElement('form');
        form.method = 'POST';
        form.action = currentAction;
        document.body.appendChild(form);
        form.submit();
    });

    // close when clicking outside
    modal && modal.addEventListener('click', function(e){
        if (e.target === modal) { modal.classList.remove('open'); currentAction = null; }
    });
});
