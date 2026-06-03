    /* ═══════════════════════════════════════════════════════════
    QuickShip Nacional — app.js
        Handles: edit modal
    ═══════════════════════════════════════════════════════════ */

    document.addEventListener('DOMContentLoaded', function () {

        /* ── EDIT MODAL ──────────────────────────────────────── */
        const modal      = document.getElementById('editModal');
        const editForm   = document.getElementById('editForm');
        const closeBtn   = document.getElementById('modalClose');
        const cancelBtn  = document.getElementById('modalCancelBtn');
        const backdrop   = document.getElementById('modalBackdrop');
        const editBtns   = document.querySelectorAll('[data-edit-btn]');

        function openModal(data) {
            document.getElementById('edit_id').value      = data.id;
            document.getElementById('edit_origen').value  = data.origen;
            document.getElementById('edit_destino').value = data.destino;
            document.getElementById('edit_estado').value  = data.estado;
            editForm.action = `/pedidos/update/${data.id}`;
            modal.setAttribute('aria-hidden', 'false');
            modal.classList.add('open');
            document.getElementById('edit_origen').focus();
        }

        function closeModal() {
            modal.classList.remove('open');
            modal.setAttribute('aria-hidden', 'true');
        }

        editBtns.forEach(btn => {
            btn.addEventListener('click', e => {
                e.preventDefault();
                openModal({
                    id:      btn.dataset.id,
                    origen:  btn.dataset.origen,
                    destino: btn.dataset.destino,
                    estado:  btn.dataset.estado,
                });
            });
        });

        closeBtn  && closeBtn.addEventListener('click', closeModal);
        cancelBtn && cancelBtn.addEventListener('click', closeModal);
        backdrop  && backdrop.addEventListener('click', closeModal);

        document.addEventListener('keydown', e => {
            if (e.key === 'Escape' && modal.classList.contains('open')) closeModal();
        });

    });