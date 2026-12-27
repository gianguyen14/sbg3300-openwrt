'use strict';
'require view';
'require form';
'require fs';
'require poll';
'require ui';

function call(what) {
	return fs.exec('/usr/sbin/failover-agent', [ what ]).then(function(r) {
		if (r.code !== 0)
			throw new Error(r.stderr || ('mã ' + r.code));
		return JSON.parse(r.stdout);
	});
}

function statusText(s) {
	var net = !s.enabled ? 'Đang tắt'
		: !s.down ? 'Đang dùng mạng của GW040-NS'
		: s.on_iphone ? 'GW040-NS mất Internet, đang dùng 4G của iPhone'
		: 'GW040-NS mất Internet, chưa có 4G dự phòng';
	return [
		[ 'Internet', net ],
		[ 'iPhone', s.phone ? 'Sẵn sàng' : 'Chưa cắm hoặc chưa bật Điểm truy cập cá nhân' ],
		[ 'GW040-NS', s.gateway || 'Chưa biết địa chỉ' ],
		[ 'Trợ lý', s.agent ? 'Đang chạy' : 'Chưa chạy' ]
	];
}

function fill(node, rows) {
	node.replaceChildren.apply(node, rows.map(function(r) {
		return E('tr', { 'class': 'tr' }, [
			E('td', { 'class': 'td left', 'width': '33%' }, [ r[0] ]),
			E('td', { 'class': 'td left' }, [ r[1] ])
		]);
	}));
}

function dialog(title, body) {
	ui.showModal(title, body.concat([
		E('div', { 'class': 'right' }, [ E('button', { 'class': 'btn', 'click': ui.hideModal }, [ 'Đóng' ]) ])
	]));
}

function button(section, name, title, text, what, show) {
	var o = section.option(form.Button, name, title);
	o.inputtitle = text;
	o.inputstyle = 'action';
	o.onclick = function() {
		ui.showModal(title, [ E('p', { 'class': 'spinning' }, [ 'Đang chạy…' ]) ]);
		return call(what).then(show).catch(function(e) {
			dialog(title, [ E('p', {}, [ 'Lỗi: ' + e.message ]) ]);
		});
	};
	return o;
}

return view.extend({
	load: function() {
		return call('status').catch(function() { return null; });
	},

	render: function(first) {
		var table = E('table', { 'class': 'table' });
		var refresh = function(s) {
			fill(table, s ? statusText(s) : [ [ 'Trạng thái', 'Không đọc được' ] ]);
		};
		refresh(first);
		poll.add(function() {
			return call('status').catch(function() { return null; }).then(refresh);
		}, 10);

		var m = new form.Map('failover', '4G dự phòng & trợ lý',
			'Mất Internet qua GW040-NS thì chuyển sang 4G của iPhone cắm USB, có lại thì chuyển về. Trợ lý trả lời và làm việc qua Telegram.');
		var s = m.section(form.NamedSection, 'main', 'failover');
		s.addremove = false;
		s.tab('general', 'Chung');
		s.tab('telegram', 'Telegram');
		s.tab('agent', 'Trợ lý');
		s.tab('gateway', 'GW040-NS');
		s.tab('devices', 'Thiết bị khác');

		var o = s.taboption('general', form.Flag, 'enabled', 'Bật');
		o.rmempty = false;

		o = s.taboption('general', form.Value, 'detect', 'Chuyển sang 4G sau (giây)',
			'Mất Internet liên tục bấy nhiêu giây thì chuyển. Rút cáp thì chuyển ngay. Số nhỏ thì nhanh hơn nhưng dễ chuyển nhầm khi mạng chập chờn.');
		o.datatype = 'range(2,300)';
		o.default = '5';
		o.rmempty = false;
		o = s.taboption('general', form.Value, 'recover', 'Chuyển về sau (giây)',
			'GW040-NS có Internet lại ổn định bấy nhiêu giây thì chuyển về.');
		o.datatype = 'range(2,600)';
		o.default = '15';
		o.rmempty = false;

		o = s.taboption('telegram', form.Value, 'telegram_token', 'Token của bot',
			'Tạo bot với @BotFather. Để trống thì không báo và trợ lý không nhận tin.');
		o.password = true;
		o = s.taboption('telegram', form.Value, 'telegram_chat', 'Chat ID',
			'Bot chỉ nghe chat này. Chưa biết thì lưu token, nhắn cho bot một tin, rồi bấm Tìm chat ID.');
		o.validate = function(id, v) {
			return (!v || /^-?[0-9]+$/.test(v)) ? true : 'Chat ID là một số';
		};

		o = s.taboption('agent', form.ListValue, 'provider', 'Dùng AI của');
		o.value('custom', 'Tự chọn (API kiểu OpenAI)');
		o.value('claude', 'Claude');
		o.default = 'custom';
		o.rmempty = false;
		o = s.taboption('agent', form.Value, 'base_url', 'Địa chỉ API',
			'Chọn sẵn hoặc tự điền. Với Ollama, thay bằng địa chỉ máy tính đang chạy nó.');
		o.value('https://generativelanguage.googleapis.com/v1beta/openai', 'Google Gemini');
		o.value('https://api.groq.com/openai/v1', 'Groq');
		o.value('https://openrouter.ai/api/v1', 'OpenRouter');
		o.value('http://192.168.10.100:11434/v1', 'Ollama trong nhà');
		o.depends('provider', 'custom');
		o.validate = function(id, v) {
			return (!v || /^https?:\/\/[^\s]+$/.test(v)) ? true : 'Địa chỉ bắt đầu bằng http:// hoặc https://';
		};
		o = s.taboption('agent', form.Value, 'custom_model', 'Tên model',
			'Chép đúng tên từ trang của nhà cung cấp. Model phải hỗ trợ gọi công cụ (tool calling). Điền nhiều model cách nhau bằng dấu phẩy thì cái trước hỏng sẽ dùng cái sau. Để trống thì không có trợ lý.');
		o.depends('provider', 'custom');
		o = s.taboption('agent', form.ListValue, 'model', 'Model');
		o.value('claude-haiku-5-5', 'Haiku 5.5 (rẻ nhất)');
		o.value('claude-sonnet-5-6', 'Sonnet 5.6');
		o.value('claude-opus-5-6', 'Opus 5.6 (giỏi nhất, đắt nhất)');
		o.default = 'claude-opus-5-6';
		o.depends('provider', 'claude');
		o = s.taboption('agent', form.Value, 'api_key', 'API key', 'Ollama trong nhà thì để trống.');
		o.password = true;
		o = s.taboption('agent', form.Flag, 'confirm', 'Hỏi trước khi chạy lệnh',
			'Trợ lý gửi từng lệnh qua Telegram và chỉ chạy khi bạn trả lời ok. Tắt đi thì nó có toàn quyền trên mọi router nó vào được mà không hỏi.');
		o.default = '1';
		o.rmempty = false;
		o = s.taboption('agent', form.Flag, 'allow_reboot', 'Cho khởi động lại GW040-NS',
			'Khi xử lý sự cố, tối đa một lần mỗi sự cố, không cần hỏi.');
		o.rmempty = false;

		o = s.taboption('gateway', form.Value, 'gateway', 'Địa chỉ', 'Để trống thì lấy gateway của WAN.');
		o.datatype = 'host';
		o.rmempty = true;
		o = s.taboption('gateway', form.Value, 'gateway_user', 'Tài khoản SSH');
		o.default = 'root';

		o = s.taboption('devices', form.DynamicList, 'device', 'Router khác',
			'Các router OpenWrt khác để trợ lý xem và quản lý, mỗi dòng một máy: tên=địa chỉ, ví dụ H196A-1=192.168.1.20. Máy đó phải nhận khoá SSH ở mục Công cụ bên dưới.');
		o.validate = function(id, v) {
			return (!v || /^[^=]+=([A-Za-z0-9_-]+@)?[A-Za-z0-9.:-]+$/.test(v)) ? true : 'Viết dạng tên=địa chỉ';
		};

		var tools = m.section(form.NamedSection, 'main', 'failover', 'Công cụ', 'Dùng cấu hình đã lưu: bấm Lưu & Áp dụng trước.');
		button(tools, '_chats', 'Tìm chat ID', 'Tìm', 'chats', function(r) {
			dialog('Tìm chat ID', r.error ? [ E('p', {}, [ 'Lỗi: ' + r.error ]) ]
				: !r.chats.length ? [ E('p', {}, [ 'Chưa thấy tin nào. Nhắn cho bot một tin rồi thử lại.' ]) ]
				: r.chats.map(function(c) { return E('p', {}, [ c.name + ': ', E('code', {}, [ c.id ]) ]); }));
		});
		button(tools, '_key', 'Khoá SSH', 'Tạo hoặc xem', 'key', function(r) {
			dialog('Khoá SSH', r.error ? [ E('p', {}, [ 'Lỗi: ' + r.error ]) ] : [
				E('p', {}, [ 'Trên GW040-NS và từng router khác, thêm dòng này ở Hệ thống → Quản trị → Khoá SSH:' ]),
				E('pre', { 'style': 'white-space:pre-wrap;word-break:break-all' }, [ r.key ])
			]);
		});
		button(tools, '_check', 'Kiểm tra', 'Gửi tin thử và kiểm tra', 'check', function(r) {
			dialog('Kiểm tra', [ [ 'Telegram', r.telegram ], [ 'AI', r.api ], [ 'SSH tới GW040-NS', r.gateway ] ]
				.concat(Object.keys(r.devices || {}).map(function(n) { return [ 'SSH tới ' + n, r.devices[n] ]; }))
				.map(function(x) { return E('p', {}, [ x[0] + ': ' + x[1] ]); }));
		});

		return m.render().then(function(node) {
			return E('div', {}, [ E('div', { 'class': 'cbi-section' }, [ E('h3', {}, [ 'Trạng thái' ]), table ]), node ]);
		});
	}
});
