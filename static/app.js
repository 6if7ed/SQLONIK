'use strict';
const creatable = new Set(['author', 'venue', 'project', 'keyword', 'rubric', 'characteristic',
	'organization', 'department', 'classifier', 'data_source'
]);

async function lookup(table, q, key, id) {
	const params = new URLSearchParams({
		q,
		key
	});
	if (id) params.set('id', id);
	const r = await fetch('/lookup/' + encodeURIComponent(table) + '/?' + params, {
		headers: {
			Accept: 'application/json'
		}
	});
	if (!r.ok || !r.headers.get('content-type')?.includes('application/json')) throw new Error(
		'Поиск недоступен. Проверьте вход и повторите.');
	return (await r.json()).results;
}


function searchBox(input, box, run, choose) {
	let timer, sequence = 0;
	const cancel = () => {
		++sequence;
		clearTimeout(timer);
		box.replaceChildren();
	};
	const search = () => {
		clearTimeout(timer);
		const ticket = ++sequence;
		box.textContent = 'Поиск…';
		timer = setTimeout(async () => {
			try {
				const results = await run(input.value);
				// Ответ на предыдущий ввод мог прийти позже нового.
				if (ticket !== sequence) return;
				box.replaceChildren();
				if (!results.length) {
					box.textContent = 'Ничего не найдено.';
					return;
				}
				for (const r of results) {
					const b = document.createElement('button');
					b.type = 'button';
					b.textContent = r.text;
					b.addEventListener('click', () => {
						cancel();
						choose(r);
					});
					box.append(b);
				}
			} catch (e) {
				if (ticket === sequence) box.textContent = e.message;
			}
		}, 250);
	};
	input.addEventListener('input', search);
	input.addEventListener('focus', search);
	input.addEventListener('keydown', e => {
		if (e.key === 'Escape') {
			cancel();
			e.preventDefault();
		}
		if (e.key === 'ArrowDown') {
			box.querySelector('button')?.focus();
			e.preventDefault();
		}
		if (e.key === 'Enter' && box.querySelector('button')) {
			box.querySelector('button').click();
			e.preventDefault();
		}
	});
	return cancel;
}
let dialogSequence = 0;

async function openCreate(table, choose, query = '') {
	const opener = document.activeElement,
		dialog = document.createElement('dialog');
	dialog.className = 'quick-dialog';
	dialog.setAttribute('aria-label', 'Добавить запись');
	dialog.textContent = 'Загрузка формы…';
	document.body.append(dialog);
	dialog.showModal();
	dialog.addEventListener('close', () => {
		dialog.remove();
		opener?.focus();
	});
	const load = html => {
		dialog.innerHTML = html;
		const suffix = '-dialog-' + (++dialogSequence);
		dialog.querySelectorAll('[id]').forEach(el => {
			const old = el.id;
			el.id += suffix;
			dialog.querySelectorAll('label').forEach(label => {
				if (label.htmlFor === old) label.htmlFor = el.id;
			});
		});
		enhanceLookups(dialog);
		enhanceSuggestions(dialog);
		dialog.querySelector('[data-close-dialog]').addEventListener('click', () => dialog
			.close());
		const form = dialog.querySelector('form');
		form.addEventListener('submit', async e => {
			e.preventDefault();
			const buttons = [...form.querySelectorAll('button')];
			buttons.forEach(b => b.disabled = true);
			try {
				const response = await fetch(form.action, {
					method: 'POST',
					body: new FormData(form),
					headers: {
						Accept: 'application/json'
					}
				});
				if (!response.headers.get('content-type')?.includes(
						'application/json')) throw new Error(
					'Не удалось сохранить. Проверьте вход и повторите.');
				const data = await response.json();
				if (response.ok && data.result) {
					choose(data.result);
					dialog.close();
				} else if (data.html) load(data.html);
				else throw new Error('Не удалось сохранить запись.');
			} catch (error) {
				form.querySelector('[data-quick-error]').textContent = error
					.message;
				buttons.forEach(b => b.disabled = false);
			}
		});
		dialog.querySelector('input:not([type=hidden]),select,textarea')?.focus();
	};
	try {
		const response = await fetch('/quick-create/' + table + '/', {
			headers: {
				Accept: 'application/json'
			}
		});
		if (!response.ok || !response.headers.get('content-type')?.includes('application/json'))
			throw new Error('Форма недоступна. Проверьте права и вход.');
		load((await response.json()).html);
		// Фамилия может состоять из нескольких слов, поэтому ФИО вводят по частям.
		const name = table === 'keyword' ? 'original_text' : table === 'venue' ? 'title' :
			table === 'author' ? null : 'name';
		const input = name && dialog.querySelector('[name="' + name + '"]');
		if (input && query) input.value = query;
	} catch (error) {
		dialog.replaceChildren();
		const p = document.createElement('p');
		p.textContent = error.message;
		const b = document.createElement('button');
		b.textContent = 'Закрыть';
		b.addEventListener('click', () => dialog.close());
		dialog.append(p, b);
	}
}


function enhanceLookups(root = document) {
	root.querySelectorAll('[data-lookup]:not([data-enhanced])').forEach(field => {
		field.dataset.enhanced = '1';
		const input = document.createElement('input');
		input.type = 'search';
		input.id = field.id + '-search';
		input.placeholder = 'Введите название, ФИО или ID';
		input.autocomplete = 'off';
		const label = field.labels[0];
		input.setAttribute('aria-label', 'Поиск: ' + (label?.textContent || ''));
		if (label) label.htmlFor = input.id;
		const box = document.createElement('div');
		box.className = 'lookup-results';
		box.setAttribute('aria-live', 'polite');
		const selected = document.createElement('p');
		selected.className = 'lookup-selected';
		selected.setAttribute('aria-live', 'polite');
		const required = field.required;
		field.required = false;
		field.type = 'hidden';
		field.after(input, selected, box);
		const choose = r => {
			cancel();
			field.value = r.id;
			selected.textContent = 'Выбрано: ' + r.text;
			input.value = '';
			input.required = false;
			field.dispatchEvent(new Event('change', {
				bubbles: true
			}));
		};
		const cancel = searchBox(input, box, q => lookup(field.dataset.lookup, q, field
			.dataset.key), choose);
		const clear = document.createElement('button');
		clear.type = 'button';
		clear.textContent = 'Очистить';
		clear.addEventListener('click', () => {
			cancel();
			field.value = '';
			selected.textContent = '';
			input.value = '';
			input.required = required;
		});
		box.after(clear);
		input.addEventListener('input', () => {
			field.value = '';
			selected.textContent = '';
			input.required = required;
		});
		input.required = required && !field.value;
		if (creatable.has(field.dataset.lookup) && !field.dataset.noCreate) {
			const create = document.createElement('button');
			create.type = 'button';
			create.textContent = 'Добавить здесь';
			create.className = 'create-reference';
			create.addEventListener('click', () => openCreate(field.dataset.lookup, choose,
				input.value));
			clear.after(create);
		}
		if (field.disabled) {
			input.disabled = true;
			clear.disabled = true;
			if (clear.nextElementSibling?.classList.contains('create-reference')) clear
				.nextElementSibling.disabled = true;
		}
		if (field.value) lookup(field.dataset.lookup, '', field.dataset.key, field.value)
			.then(a => {
				selected.textContent = a[0] ? 'Выбрано: ' + a[0].text :
					'Запись не найдена: ID ' + field.value;
			}).catch(e => {
				selected.textContent = e.message;
			});
	});
}


function enhanceSuggestions(root = document) {
	root.querySelectorAll('input[name$="language"]:not([list])').forEach(input => {
		input.setAttribute('list', 'language-suggestions');
		input.placeholder = 'ru, en, 中文 или другое обозначение';
	});
}
const languageList = document.createElement('datalist');
languageList.id = 'language-suggestions';
for (const lang of ['ru', 'en', 'de', 'fr', 'es', 'zh', 'ja']) {
	const option = document.createElement('option');
	option.value = lang;
	languageList.append(option);
}
document.body.append(languageList);
enhanceLookups();
enhanceSuggestions();
// В форме показываем имена, а на сервер отправляем ID в порядке подписей под статьёй.
const authors = document.querySelector('[data-authors]');
if (authors) {
	let ids = authors.value.split(',').filter(Boolean),
		labels = new Map();
	const list = document.querySelector('#selected-authors');
	const info = JSON.parse(document.getElementById('author-info').textContent);
	const draw = () => {
		authors.value = ids.join(',');
		list.replaceChildren();
		ids.forEach((id, i) => {
			const li = document.createElement('li');
			const text = document.createElement('span');
			text.textContent = labels.get(id) || 'Автор ID ' + id;
			li.append(text);
			for (const [caption, action] of [
				['↑', () => {
					if (i > 0) [ids[i - 1], ids[i]] = [ids[i], ids[i - 1]];
				}],
				['↓', () => {
					if (i < ids.length - 1) [ids[i + 1], ids[i]] = [ids[i], ids[i + 1]];
				}],
				['Убрать', () => ids.splice(i, 1)]
			]) {
				const b = document.createElement('button');
				b.type = 'button';
				b.textContent = caption;
				b.setAttribute('aria-label', caption + ' ' + text.textContent);
				b.addEventListener('click', () => {
					action();
					draw();
				});
				li.append(b);
			}
			const item = info[id] || (info[id] = {}),
				line = document.createElement('div');
			line.className = 'author-options';
			const label = document.createElement('label'),
				check = document.createElement('input');
			check.type = 'checkbox';
			check.name = 'author_info-' + id + '-corresponding';
			check.checked = Boolean(item.corresponding);
			check.addEventListener('change', () => item.corresponding = check
				.checked);
			label.append(check, ' Ответственный автор');
			const credited = document.createElement('input');
			credited.name = 'author_info-' + id + '-credited_name';
			credited.value = item.credited_name || '';
			credited.placeholder = 'Имя как в публикации (необязательно)';
			credited.setAttribute('aria-label', 'Имя в публикации: ' + text
				.textContent);
			credited.addEventListener('input', () => item.credited_name = credited
				.value);
			line.append(label, credited);
			li.append(line);
			list.append(li);
		});
	};
	draw();
	for (const id of ids) lookup('author', '', 'author_id', id).then(a => {
		if (a[0]) labels.set(id, a[0].text);
		draw();
	}).catch(() => {});
	const input = document.querySelector('#author-search');
	const choose = r => {
		const id = String(r.id);
		if (!ids.includes(id)) ids.push(id);
		labels.set(id, r.text);
		input.value = '';
		draw();
	};
	searchBox(input, document.querySelector('#author-results'), q => lookup('author', q,
		'author_id'), choose);
	document.getElementById('create-author').addEventListener('click', () => {
		openCreate('author', choose, input.value);
	});
}
document.querySelectorAll('[data-section]').forEach(section => {
	const total = section.querySelector('[name$="-TOTAL_FORMS"]'),
		container = section.querySelector('[data-rows]');
	const refresh = () => {
		let count = 0;
		container.querySelectorAll('[data-related-row]').forEach(row => {
			const deleted = row.querySelector('[name$="-DELETE"]')?.checked;
			row.classList.toggle('marked-delete', deleted);
			if (!deleted) count++;
			row.querySelectorAll('input,select,textarea').forEach(input => {
				if (deleted) {
					if (!('requiredBeforeDelete' in input.dataset))
						input.dataset.requiredBeforeDelete = String(
							input.required);
					input.required = false;
				} else if ('requiredBeforeDelete' in input.dataset) {
					input.required = input.dataset
						.requiredBeforeDelete === 'true';
					delete input.dataset.requiredBeforeDelete;
				}
			});
		});
		section.querySelector('[data-row-count]').textContent = '(' + count + ')';
	};
	section.addEventListener('change', refresh);
	section.querySelector('[data-add-row]').addEventListener('click', () => {
		const index = Number(total.value);
		if (index >= 200) {
			window.alert('В этом разделе можно добавить до 200 строк.');
			return;
		}
		const template = document.createElement('template');
		template.innerHTML = section.querySelector('[data-row-template]').innerHTML
			.replaceAll('__prefix__', String(index));
		const row = template.content.firstElementChild;
		container.append(row);
		total.value = index + 1;
		for (const name of ['position', 'event_order']) {
			const field = row.querySelector('[name$="-' + name + '"]');
			if (field) {
				const values = [...container.querySelectorAll('[name$="-' + name +
					'"]')].map(x => Number(x.value) || 0);
				field.value = Math.max(0, ...values) + 1;
			}
		}
		if (section.dataset.section === 'publication_rubrics') {
			row.querySelector('[name$="-method"]').value = 'manual';
			row.querySelector('[name$="-review_state"]').value = 'pending';
		}
		enhanceLookups(row);
		enhanceSuggestions(row);
		refresh();
		row.querySelector(
				'input:not([type=hidden]):not([type=checkbox]),select,textarea')
			?.focus();
	});
	refresh();
});
document.querySelectorAll('.record-form').forEach(form => form.addEventListener('invalid', e => {
	e.target.closest('details')?.setAttribute('open', '');
}, true));
const accountAuthor = document.querySelector('[data-account-author]');
if (accountAuthor) {
	const checkbox = accountAuthor.querySelector('[name=create_author]'),
		existing = accountAuthor.querySelector('[data-existing-author]'),
		fresh = accountAuthor.querySelector('[data-new-author]');
	const toggle = () => {
		existing.hidden = checkbox.checked;
		fresh.hidden = !checkbox.checked;
		existing.querySelectorAll('input,button').forEach(input => input.disabled = checkbox
			.checked);
		fresh.querySelectorAll('input').forEach(input => {
			input.disabled = !checkbox.checked;
			input.required = checkbox.checked && ['last_name', 'first_name'].includes(
				input.name);
		});
	};
	checkbox.addEventListener('change', toggle);
	toggle();
}

const selectAllPublications = document.getElementById('check-all-publications');
if (selectAllPublications) {
	selectAllPublications.addEventListener('change', () => {
		for (const input of document.querySelectorAll('input[name="publication"]')) {
			input.checked = selectAllPublications.checked;
		}
	});
}

const exportForm = document.getElementById('contract-export');
if (exportForm) {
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
}

const publicationForm = document.querySelector('[data-publication-form]');
if (publicationForm) {
	const year = publicationForm.elements.namedItem('publication_year');
	const date = publicationForm.elements.namedItem('bibliography-published_on');
	if (year && date) {
		function checkYear() {
			const mismatch = year.value && date.value && date.value.slice(0, 4) !== year.value;
			date.setCustomValidity(mismatch ? 'Год даты и год публикации должны совпадать.' : '');
		}

		year.addEventListener('input', checkYear);
		date.addEventListener('input', checkYear);
		checkYear();
	}
}
