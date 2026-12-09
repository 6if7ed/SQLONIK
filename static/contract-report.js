const exportForm = document.getElementById('contract-export');

exportForm.addEventListener('formdata', event => {
	const rows = exportForm.querySelectorAll('tr[data-publication]');
	const records = Array.from(rows, row => ({
		id: Number(row.dataset.publication),
		values: Array.from(row.querySelectorAll('textarea'), cell => cell.value),
	}));

	// Сотни отдельных полей могут превысить лимит POST. Отправляем их одним списком.
	for (const row of records) {
		event.formData.delete('row-' + row.id);
	}
	event.formData.set('cells', JSON.stringify(records));
});

exportForm.querySelector('button').disabled = false;
