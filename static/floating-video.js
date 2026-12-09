(() => {
	const panel = document.getElementById('floating-video');
	const opener = document.getElementById('open-floating-video');
	const video = panel.querySelector('video');
	const handle = panel.querySelector('.video-handle');
	const error = panel.querySelector('.video-error');
	const sizeButtons = panel.querySelectorAll('[data-size]');
	const seek = panel.querySelector('.video-seek');
	const key = 'slonik.beta.video.v1';
	const clamp = (n, low, high) => Math.min(high, Math.max(low, n));

	function read(storage) {
		try {
			return JSON.parse(window[storage].getItem(key)) || {};
		} catch {
			return {};
		}
	}

	function write(storage, value) {
		try {
			window[storage].setItem(key, JSON.stringify(value));
		} catch {}
	}
	const layout = {
		x: 1,
		y: 1,
		folded: true,
		...read('localStorage')
	};
	if (layout.format !== 'portrait') {
		layout.width = 168;
		layout.format = 'portrait';
	}
	const playback = {
		time: 0,
		playing: true,
		muted: true,
		volume: 1,
		...read('sessionStorage')
	};
	const margin = 8;
	const remember = () => write('localStorage', layout);
	let drag = null;
	let ready = false;
	let savedAt = 0;

	function render() {
		panel.hidden = layout.folded;
		opener.hidden = !layout.folded;
		if (layout.folded) return;
		const toolbar = panel.querySelector('.video-toolbar').offsetHeight;
		const chrome = toolbar + seek.offsetHeight + (error.hidden ? 0 : error.offsetHeight) +
		2;
		const max = Math.max(1, Math.min(innerWidth - 2 * margin, Math.floor((innerHeight -
			chrome - 2 * margin) * 7 / 15)));
		const min = Math.min(128, max);
		const width = clamp(layout.width, min, max);
		panel.style.width = width + 'px';
		const dx = Math.max(0, innerWidth - panel.offsetWidth - 2 * margin);
		const dy = Math.max(0, innerHeight - panel.offsetHeight - 2 * margin);
		panel.style.left = (margin + clamp(layout.x, 0, 1) * dx) + 'px';
		panel.style.top = (margin + clamp(layout.y, 0, 1) * dy) + 'px';
		panel.style.bottom = panel.style.right = 'auto';
		for (const button of sizeButtons)
			button.disabled = Number(button.dataset.size) < 0 ? width <= min : width >= max;
	}

	function move(x, y) {
		layout.x = clamp((x - margin) / Math.max(1, innerWidth - panel.offsetWidth - 2 *
			margin), 0, 1);
		layout.y = clamp((y - margin) / Math.max(1, innerHeight - panel.offsetHeight - 2 *
			margin), 0, 1);
		render();
	}
	handle.addEventListener('pointerdown', e => {
		if (!e.isPrimary || e.button !== 0) return;
		const box = panel.getBoundingClientRect();
		drag = {
			id: e.pointerId,
			x: e.clientX - box.left,
			y: e.clientY - box.top
		};
		handle.setPointerCapture(e.pointerId);
	});
	handle.addEventListener('pointermove', e => {
		if (drag && drag.id === e.pointerId) move(e.clientX - drag.x, e.clientY - drag
			.y);
	});
	handle.addEventListener('lostpointercapture', () => {
		drag = null;
		remember();
	});
	handle.addEventListener('keydown', e => {
		const arrows = {
			ArrowLeft: [-16, 0],
			ArrowRight: [16, 0],
			ArrowUp: [0, -16],
			ArrowDown: [0, 16]
		};
		if (!arrows[e.key]) return;
		e.preventDefault();
		const [x, y] = arrows[e.key];
		move(panel.offsetLeft + x, panel.offsetTop + y);
		remember();
	});
	for (const button of sizeButtons) button.addEventListener('click', () => {
		layout.width = Math.max(128, panel.offsetWidth + 36 * Number(button.dataset
			.size));
		render();
		remember();
	});

	function save() {
		if (ready) playback.time = video.currentTime;
		write('sessionStorage', playback);
	}

	function play() {
		video.play().catch(() => {
			if (!video.muted && playback.playing && !layout.folded) {
				video.muted = true;
				video.play().catch(() => {});
			}
		});
	}

	function load() {
		if (!video.hasAttribute('src')) {
			video.preload = 'metadata';
			video.src = video.dataset.src;
		} else if (ready && playback.playing) play();
	}
	video.muted = playback.muted;
	video.volume = clamp(playback.volume, 0, 1);
	video.addEventListener('loadedmetadata', () => {
		if (Number.isFinite(video.duration)) {
			seek.max = Math.floor(video.duration);
			seek.disabled = false;
		}
		if (Number.isFinite(video.duration) && playback.time > 0) video.currentTime =
			Math.min(playback.time, video.duration);
		ready = true;
		if (playback.playing && !layout.folded) play();
	});
	video.addEventListener('play', () => {
		playback.playing = true;
		save();
	});
	video.addEventListener('pause', () => {
		if (!layout.folded && ready) playback.playing = false;
		save();
	});
	video.addEventListener('volumechange', () => {
		playback.volume = video.volume;
		playback.muted = video.muted;
		save();
	});
	video.addEventListener('timeupdate', () => {
		if (!seek.matches(':active')) seek.value = Math.floor(video.currentTime);
		if (Date.now() - savedAt > 4000) {
			savedAt = Date.now();
			save();
		}
	});
	seek.addEventListener('change', () => {
		if (ready) video.currentTime = Number(seek.value);
	});
	video.addEventListener('seeked', save);
	window.addEventListener('pagehide', save);
	panel.querySelector('[data-fold]').addEventListener('click', () => {
		layout.folded = true;
		video.pause();
		remember();
		render();
		opener.focus();
	});
	opener.addEventListener('click', () => {
		layout.folded = false;
		remember();
		render();
		load();
		handle.focus();
	});
	video.addEventListener('error', () => {
		error.hidden = false;
		render();
	});
	panel.querySelector('[data-retry]').addEventListener('click', () => {
		ready = false;
		error.hidden = true;
		video.load();
		render();
	});
	window.addEventListener('resize', render);
	render();
	if (!layout.folded) load();
})();
