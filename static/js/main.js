document.addEventListener('DOMContentLoaded', function() {
    const startView = document.getElementById('start-view');
    const historyView = document.getElementById('history-view');
    const processView = document.getElementById('process-view');
    const workspace = document.querySelector('.workspace');
    const uploadForm = document.getElementById('upload-form');
    const fileInput = document.getElementById('file-input');
    const inputMode = document.getElementById('input-mode');
    const fileName = document.getElementById('file-name');
    const manualText = document.getElementById('manual-text');
    const customUploadBtn = document.getElementById('custom-upload-btn');
    const brandHomeBtn = document.getElementById('brand-home-btn');
    const heroHomeBtn = document.getElementById('hero-home-btn');
    const myMapsBtn = document.getElementById('my-maps-btn');
    const historyNewTaskBtn = document.getElementById('history-new-task-btn');
    const navButtons = document.querySelectorAll('.nav-pill, .nav-item');
    const fileList = document.getElementById('file-list');
    const uploadStatus = document.getElementById('upload-status');
    const heroTitle = document.getElementById('hero-title');
    const heroCopy = document.getElementById('hero-copy');
    const newTaskBtn = document.getElementById('new-task-btn');
    const stepList = document.getElementById('step-list');
    const timeline = document.querySelector('.timeline');
    const streamIndicator = document.getElementById('stream-indicator');
    const streamIndicatorText = document.getElementById('stream-indicator-text');
    const mindmapFullscreen = document.getElementById('mindmap-fullscreen');
    const fullscreenMindmapFrame = document.getElementById('fullscreen-mindmap-frame');
    const closeFullscreenBtn = document.getElementById('close-fullscreen-btn');

    const panelC = document.getElementById('panel-c');
    const panelD = document.getElementById('panel-d');
    const panelE = document.getElementById('panel-e');
    const panelLink = document.getElementById('panel-link');
    const textContent = document.getElementById('text-content');
    const mdContent = document.getElementById('md-content');
    const mindmapFrame = document.getElementById('mindmap-frame');
    const applyMdBtn = document.getElementById('apply-md-btn');
    const fullscreenBtn = document.getElementById('fullscreen-mindmap-btn');
    const expandAllBtn = document.getElementById('expand-all-btn');
    const textState = document.getElementById('text-state');
    const mdState = document.getElementById('md-state');
    const copyTextBtn = document.getElementById('copy-text-btn');
    const saveTextBtn = document.getElementById('save-text-btn');
    const copyMdBtn = document.getElementById('copy-md-btn');
    const saveMdBtn = document.getElementById('save-md-btn');
    const copyMindmapBtn = document.getElementById('copy-mindmap-btn');
    const saveMindmapBtn = document.getElementById('save-mindmap-btn');
    const copyLinkBtn = document.getElementById('copy-link-btn');
    const mindmapLink = document.getElementById('mindmap-link');
    const openLinkBtn = document.getElementById('open-link-btn');

    let currentUid = null;
    let currentEventSource = null;
    let currentMindmapUrl = '';
    let lastCenterScrollAt = 0;
    let currentOutputElement = null;
    let programmaticScrollUntil = 0;
    let autoCenterPausedByUser = false;
    let currentInputMode = 'home';
    const chapterPanels = new Map();

    const inputModes = {
        home: {
            title: '将万卷书，种成一棵思维之树',
            copy: '支持 PDF、DOCX、TXT、图片、音频、视频、微信公众号链接，也可以直接粘贴文本。系统会自动完成识别、总结和脑图生成。',
            textarea: true,
            file: true,
            accept: '.pdf,.docx,.txt,text/plain,image/*,audio/*,video/*',
            placeholder: '在这里手动输入、粘贴文本，或只粘贴一个微信公众号文章链接...',
            fileLabel: '选择文件',
            tags: ['PDF', 'DOCX', 'TXT', 'PPTX', 'XLSX', 'CSV', 'TSV', '图片文件', '音视频文件', '网页/公众号链接', '长文本']
        },
        pdf: {
            title: 'PDF 转思维导图',
            copy: '上传 PDF 文件，自动提取正文、生成 Markdown 总结，并渲染为可编辑思维导图。',
            textarea: false,
            file: true,
            accept: '.pdf,application/pdf',
            fileLabel: '上传 PDF 文件',
            tags: ['支持格式：PDF']
        },
        doc: {
            title: '文档转思维导图',
            copy: '上传 Word 或 TXT 文本文档，将章节、段落和关键信息整理成结构化导图。',
            textarea: false,
            file: true,
            accept: '.docx,.txt,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain',
            fileLabel: '上传 DOCX/TXT 文档',
            tags: ['支持格式：DOCX', 'TXT']
        },
        ebook: {
            title: '超长书籍分章节转思维导图',
            copy: '上传 PDF、DOCX 或 TXT 超长书籍，系统会先识别章节，再按章节分块生成多个 Markdown 和思维导图。',
            textarea: false,
            file: true,
            accept: '.pdf,.docx,.txt,text/plain',
            fileLabel: '上传超长书籍',
            tags: ['支持格式：PDF', 'DOCX', 'TXT', '按章节生成多个脑图']
        },
        paper: {
            title: '研究论文转思维导图',
            copy: '上传论文 PDF，聚焦研究背景、方法、实验、结论和局限。',
            textarea: false,
            file: true,
            accept: '.pdf,application/pdf',
            fileLabel: '上传论文 PDF',
            tags: ['支持格式：PDF']
        },
        slides: {
            title: '幻灯片与表格转思维导图',
            copy: '上传演示材料或表格文件，提炼页面主题、数据结构和层级关系。',
            textarea: false,
            file: true,
            accept: '.pptx,.xlsx,.csv,.tsv',
            fileLabel: '上传幻灯片或表格',
            tags: ['幻灯片', 'PPTX', '表格', 'XLSX', 'CSV', 'TSV']
        },
        web: {
            title: '网页内容转思维导图',
            copy: '粘贴网页正文或网页链接，将在线内容整理为清晰的知识树。',
            textarea: true,
            file: false,
            placeholder: '粘贴网页链接或网页正文...',
            tags: ['支持：网页链接', '网页正文']
        },
        wechat: {
            title: '微信公众号文章转思维导图',
            copy: '只粘贴一个微信公众号文章链接，系统会抓取正文并继续生成导图。',
            textarea: true,
            file: false,
            placeholder: '粘贴微信公众号文章链接，例如 https://mp.weixin.qq.com/s/...',
            tags: ['支持：mp.weixin.qq.com/s/...']
        },
        audio: {
            title: '音频文件转思维导图',
            copy: '上传音频文件，先进行 ASR 转写，再总结成 Markdown 和思维导图。',
            textarea: false,
            file: true,
            accept: 'audio/*,.wav,.mp3,.m4a,.aac,.flac,.ogg,.opus,.amr',
            fileLabel: '上传音频文件',
            tags: ['支持格式：WAV', 'MP3', 'M4A', 'AAC', 'FLAC', 'OGG', 'OPUS', 'AMR']
        },
        video: {
            title: '视频文件转思维导图',
            copy: '上传视频文件，自动提取音频、转写文本，并生成结构化导图。',
            textarea: false,
            file: true,
            accept: 'video/*,.mp4,.mov,.m4v,.avi,.mkv,.webm',
            fileLabel: '上传视频文件',
            tags: ['支持格式：MP4', 'MOV', 'M4V', 'AVI', 'MKV', 'WEBM']
        },
        'media-link': {
            title: '音视频链接转思维导图',
            copy: '粘贴音视频页面链接或已整理的音视频文字稿，生成导图。',
            textarea: true,
            file: false,
            placeholder: '粘贴音视频链接或转写文本...',
            tags: ['支持：B站/YouTube等 yt-dlp 可下载链接', '也可粘贴文字稿']
        },
        image: {
            title: '图像文件转思维导图',
            copy: '上传图片，调用图片理解能力提取内容并组织为思维导图。',
            textarea: false,
            file: true,
            accept: 'image/*,.jpg,.jpeg,.png,.webp,.gif,.bmp,.tif,.tiff',
            fileLabel: '上传图像文件',
            tags: ['支持格式：JPG', 'PNG', 'WEBP', 'GIF', 'BMP', 'TIFF']
        },
        'image-link': {
            title: '图像链接转思维导图',
            copy: '粘贴图片链接或图片相关说明，整理为可编辑思维导图。',
            textarea: true,
            file: false,
            placeholder: '粘贴图片链接或图片说明...',
            tags: ['支持：JPG/PNG/WEBP/GIF/BMP/TIFF 图片直链', '也可粘贴图片说明']
        },
        'long-text': {
            title: '长文本转思维导图',
            copy: '粘贴长篇文本、笔记或材料，自动提炼主题、层级和关键细节。',
            textarea: true,
            file: false,
            placeholder: '粘贴长文本、笔记、访谈稿或材料...',
            tags: ['支持：纯文本', '长文', '笔记', '材料']
        },
        email: {
            title: '电子邮件转思维导图',
            copy: '粘贴邮件内容或邮件线程，提炼事项、背景、决策和后续行动。',
            textarea: true,
            file: false,
            placeholder: '粘贴邮件正文或邮件线程...',
            tags: ['支持：邮件正文', '邮件线程文本']
        }
    };

    function setStatus(message, isError = false) {
        uploadStatus.textContent = message;
        uploadStatus.className = isError ? 'status-message error' : 'status-message success';
    }

    function renderMode(kind = 'home') {
        const mode = inputModes[kind] || inputModes.home;
        currentInputMode = kind;
        inputMode.value = kind;
        uploadForm.reset();
        uploadForm.querySelector('button[type="submit"]').disabled = false;
        heroTitle.textContent = mode.title;
        heroCopy.textContent = mode.copy;
        manualText.classList.toggle('hidden', !mode.textarea);
        fileInput.closest('.file-picker').classList.toggle('hidden', !mode.file);
        uploadForm.classList.toggle('file-only', mode.file && !mode.textarea);
        uploadForm.classList.toggle('text-only', mode.textarea && !mode.file);
        manualText.placeholder = mode.placeholder || inputModes.home.placeholder;
        fileInput.accept = mode.accept || '';
        fileName.textContent = mode.fileLabel || '选择文件';
        document.querySelector('.format-row').innerHTML = mode.tags.map(tag => `<span>${tag}</span>`).join('');
        clearStatus();
    }

    function clearStatus() {
        uploadStatus.textContent = '';
        uploadStatus.className = 'status-message';
    }

    function showStartView() {
        stopCurrentStream();
        startView.classList.remove('hidden');
        historyView.classList.add('hidden');
        processView.classList.add('hidden');
        currentUid = null;
        resetUploadForm();
        setActiveNav(currentInputMode === 'home' ? 'home' : currentInputMode);
    }

    function showProcessView() {
        startView.classList.add('hidden');
        historyView.classList.add('hidden');
        processView.classList.remove('hidden');
        workspace.scrollTo({ top: 0 });
    }

    function showHistoryView() {
        stopCurrentStream();
        startView.classList.add('hidden');
        processView.classList.add('hidden');
        historyView.classList.remove('hidden');
        currentUid = null;
        setActiveNav('history');
        updateFileList();
        workspace.scrollTo({ top: 0 });
    }

    function setActiveNav(route) {
        navButtons.forEach(button => {
            button.classList.toggle('active', button.dataset.route === route || button.dataset.kind === route);
        });
    }

    function addStep(message) {
        const li = document.createElement('li');
        const wechatPrefix = '用户粘贴微信公众号链接 ';
        if (String(message).startsWith(wechatPrefix)) {
            li.append(document.createTextNode(wechatPrefix));
            const badge = document.createElement('span');
            badge.className = 'step-highlight';
            badge.textContent = String(message).slice(wechatPrefix.length);
            li.appendChild(badge);
        } else {
            li.textContent = message;
        }
        stepList.appendChild(li);
    }

    function setRunning(message) {
        streamIndicator.classList.remove('hidden');
        streamIndicatorText.textContent = message;
        centerActiveOutput(streamIndicator, true);
    }

    function stopRunning(message = '') {
        if (message) streamIndicatorText.textContent = message;
        streamIndicator.classList.add('hidden');
    }

    function setPanelState(target, message) {
        target.textContent = message;
    }

    function setPanelCollapsed(panel, collapsed) {
        const button = panel.querySelector('.panel-toggle');
        panel.classList.toggle('collapsed', collapsed);
        if (button) button.textContent = collapsed ? '展开' : '折叠';
    }

    function expandAllPanels() {
        setPanelCollapsed(panelC, false);
        setPanelCollapsed(panelD, false);
    }

    function fitTextareaToContent(textarea) {
        textarea.style.height = 'auto';
        textarea.style.height = `${Math.min(textarea.scrollHeight, 430)}px`;
    }

    function isElementNearViewportCenter(element) {
        const rect = element.getBoundingClientRect();
        const viewportHeight = window.innerHeight || document.documentElement.clientHeight;
        const elementCenter = rect.top + rect.height / 2;
        return elementCenter > viewportHeight * 0.25 && elementCenter < viewportHeight * 0.75;
    }

    function centerActiveOutput(element, force = false) {
        currentOutputElement = element;
        if (autoCenterPausedByUser && !isElementNearViewportCenter(element)) return;
        if (autoCenterPausedByUser && isElementNearViewportCenter(element)) {
            autoCenterPausedByUser = false;
        }
        const now = Date.now();
        if (!force && now - lastCenterScrollAt < 700) return;
        lastCenterScrollAt = now;
        programmaticScrollUntil = now + 900;
        element.scrollIntoView({ block: 'center', behavior: 'smooth' });
    }

    function resetProcessPanels() {
        stepList.innerHTML = '';
        textContent.textContent = '';
        mdContent.value = '';
        mdContent.style.height = 'auto';
        mindmapFrame.src = 'about:blank';
        currentOutputElement = null;
        autoCenterPausedByUser = false;
        programmaticScrollUntil = 0;
        currentMindmapUrl = '';
        mindmapLink.textContent = '';
        mindmapLink.removeAttribute('href');
        openLinkBtn.setAttribute('href', '#');
        applyMdBtn.disabled = true;
        panelC.classList.add('hidden');
        panelD.classList.add('hidden');
        panelE.classList.add('hidden');
        panelLink.classList.add('hidden');
        document.querySelectorAll('.chapter-generated').forEach(element => element.remove());
        chapterPanels.clear();
        streamIndicator.classList.add('hidden');
        stopRunning();
        setPanelCollapsed(panelC, false);
        setPanelCollapsed(panelD, false);
        setPanelState(textState, '等待输入');
        setPanelState(mdState, '等待生成');
    }

    function resetUploadForm() {
        uploadForm.reset();
        fileName.textContent = (inputModes[currentInputMode] || inputModes.home).fileLabel || '选择文件';
        uploadForm.querySelector('button[type="submit"]').disabled = false;
    }

    function stopCurrentStream() {
        if (currentEventSource) {
            currentEventSource.close();
            currentEventSource = null;
        }
    }

    function markUserNavigation() {
        if (!currentOutputElement) return;
        if (Date.now() < programmaticScrollUntil) return;
        autoCenterPausedByUser = true;
    }

    workspace.addEventListener('scroll', () => {
        if (!currentOutputElement) return;
        if (Date.now() < programmaticScrollUntil) return;
        autoCenterPausedByUser = !isElementNearViewportCenter(currentOutputElement);
    }, { passive: true });
    workspace.addEventListener('wheel', markUserNavigation, { passive: true });
    workspace.addEventListener('touchstart', markUserNavigation, { passive: true });
    document.addEventListener('keydown', event => {
        const scrollKeys = ['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' '];
        if (scrollKeys.includes(event.key)) markUserNavigation();
    });

    function defaultFilename(extension) {
        const prefix = currentUid ? `mindmap-${currentUid}` : `mindmap-${Date.now()}`;
        return `${prefix}.${extension}`;
    }

    function downloadBlob(content, filename, type) {
        const blob = content instanceof Blob ? content : new Blob([content], { type });
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
    }

    async function copyText(value, label) {
        if (!value) {
            addStep(`${label}内容为空，无法复制`);
            return;
        }
        try {
            if (navigator.clipboard?.writeText) {
                await navigator.clipboard.writeText(value);
            } else {
                const textarea = document.createElement('textarea');
                textarea.value = value;
                textarea.setAttribute('readonly', '');
                textarea.style.position = 'fixed';
                textarea.style.left = '-9999px';
                document.body.appendChild(textarea);
                textarea.select();
                document.execCommand('copy');
                textarea.remove();
            }
            addStep(`${label}已复制`);
        } catch (error) {
            addStep(`${label}复制失败：${error.message}`);
        }
    }

    function resolveMindmapUrl(path) {
        return new URL(path, window.location.origin).href;
    }

    function setMindmapUrl(path) {
        currentMindmapUrl = resolveMindmapUrl(path);
        mindmapLink.innerHTML = '';
        const link = document.createElement('a');
        link.href = currentMindmapUrl;
        link.target = '_blank';
        link.rel = 'noopener';
        link.textContent = currentMindmapUrl;
        mindmapLink.appendChild(link);
        openLinkBtn.href = currentMindmapUrl;
        panelLink.classList.remove('hidden');
    }

    function setMindmapUrls(items) {
        const urls = items.map(item => ({
            title: item.title || '章节脑图',
            url: resolveMindmapUrl(item.url)
        }));
        currentMindmapUrl = urls.map(item => `${item.title}: ${item.url}`).join('\n');
        mindmapLink.removeAttribute('href');
        mindmapLink.innerHTML = '';
        urls.forEach(item => {
            const link = document.createElement('a');
            link.href = item.url;
            link.target = '_blank';
            link.rel = 'noopener';
            link.textContent = `${item.title}：${item.url}`;
            link.style.display = 'block';
            mindmapLink.appendChild(link);
        });
        openLinkBtn.href = urls[0]?.url || '#';
        panelLink.classList.remove('hidden');
    }

    function escapeHtml(value) {
        return String(value || '').replace(/[&<>"']/g, char => ({
            '&': '&amp;',
            '<': '&lt;',
            '>': '&gt;',
            '"': '&quot;',
            "'": '&#39;'
        })[char]);
    }

    function createChapterPanels(index, title, chunks) {
        if (chapterPanels.has(index)) return chapterPanels.get(index);

        const mdPanel = document.createElement('section');
        mdPanel.className = 'timeline-item chapter-generated';
        mdPanel.innerHTML = `
            <div class="timeline-dot"></div>
            <div class="timeline-card">
                <div class="panel-header">
                    <div>
                        <h2>Markdown 总结 · ${escapeHtml(title)}</h2>
                        <span class="panel-state">章节 ${index} · ${chunks || 1} 个内容块</span>
                    </div>
                    <div class="panel-actions">
                        <button type="button" data-action="copy-md">复制</button>
                        <button type="button" data-action="save-md">保存</button>
                    </div>
                </div>
                <textarea class="text-surface markdown-editor" spellcheck="false"></textarea>
            </div>
        `;

        const mapPanel = document.createElement('section');
        mapPanel.className = 'timeline-item chapter-generated hidden';
        mapPanel.innerHTML = `
            <div class="timeline-dot"></div>
            <div class="timeline-card mindmap-card">
                <div class="panel-header compact">
                    <div>
                        <h2>思维导图 · ${escapeHtml(title)}</h2>
                        <span class="panel-state">章节 ${index}</span>
                    </div>
                    <div class="panel-actions">
                        <button type="button" data-action="copy-map">复制</button>
                        <button type="button" data-action="save-map">保存图片</button>
                        <button type="button" data-action="fullscreen-map">全屏脑图</button>
                        <a class="button-link" href="#" target="_blank" rel="noopener" data-action="open-map">打开</a>
                    </div>
                </div>
                <div class="mindmap-frame-wrap">
                    <iframe src="about:blank" title="Chapter Mindmap Preview"></iframe>
                </div>
            </div>
        `;

        timeline.insertBefore(mdPanel, panelLink);
        timeline.insertBefore(mapPanel, panelLink);

        const textarea = mdPanel.querySelector('textarea');
        mdPanel.querySelector('[data-action="copy-md"]').addEventListener('click', () => copyText(textarea.value, `${title} Markdown`));
        mdPanel.querySelector('[data-action="save-md"]').addEventListener('click', () => {
            downloadBlob(textarea.value, `chapter-${String(index).padStart(3, '0')}.md`, 'text/markdown;charset=utf-8');
            addStep(`《${title}》Markdown 已保存`);
        });

        const panels = {
            mdPanel,
            mapPanel,
            textarea,
            iframe: mapPanel.querySelector('iframe'),
            openLink: mapPanel.querySelector('[data-action="open-map"]')
        };
        mapPanel.querySelector('[data-action="copy-map"]').addEventListener('click', () => copyMindmapImage(panels.iframe, `${title} 思维导图`));
        mapPanel.querySelector('[data-action="save-map"]').addEventListener('click', () => saveMindmapImage(panels.iframe, `chapter-${String(index).padStart(3, '0')}`));
        mapPanel.querySelector('[data-action="fullscreen-map"]').addEventListener('click', () => openMindmapFullscreen(panels.iframe.src));
        chapterPanels.set(index, panels);
        return panels;
    }

    function getMindmapSvgElement(frame = mindmapFrame) {
        const doc = frame.contentDocument || frame.contentWindow?.document;
        return doc?.querySelector('svg');
    }

    function serializeMindmapSvg(frame = mindmapFrame) {
        const svg = getMindmapSvgElement(frame);
        if (!svg) throw new Error('思维导图尚未加载完成');
        const clonedSvg = svg.cloneNode(true);
        const box = svg.getBBox ? svg.getBBox() : svg.getBoundingClientRect();
        const rect = svg.getBoundingClientRect();
        const width = Math.max(Math.ceil(box.width || rect.width), 1200);
        const height = Math.max(Math.ceil(box.height || rect.height), 800);
        if (!clonedSvg.getAttribute('xmlns')) {
            clonedSvg.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
        }
        if (!clonedSvg.getAttribute('viewBox')) {
            clonedSvg.setAttribute('viewBox', `${Math.floor(box.x || 0)} ${Math.floor(box.y || 0)} ${width} ${height}`);
        }
        clonedSvg.setAttribute('width', width);
        clonedSvg.setAttribute('height', height);
        return new XMLSerializer().serializeToString(clonedSvg);
    }

    async function renderMindmapPngBlob(frame = mindmapFrame) {
        const svgText = serializeMindmapSvg(frame);
        const svgBlob = new Blob([svgText], { type: 'image/svg+xml;charset=utf-8' });
        const url = URL.createObjectURL(svgBlob);
        try {
            const image = new Image();
            image.decoding = 'async';
            image.src = url;
            await image.decode();
            const canvas = document.createElement('canvas');
            canvas.width = image.naturalWidth || 1200;
            canvas.height = image.naturalHeight || 800;
            const context = canvas.getContext('2d');
            context.fillStyle = '#ffffff';
            context.fillRect(0, 0, canvas.width, canvas.height);
            context.drawImage(image, 0, 0);
            return await new Promise((resolve, reject) => {
                canvas.toBlob(blob => {
                    if (blob) resolve(blob);
                    else reject(new Error('图片导出失败'));
                }, 'image/png');
            });
        } finally {
            URL.revokeObjectURL(url);
        }
    }

    async function copyMindmapImage(frame = mindmapFrame, label = '思维导图') {
        try {
            const pngBlob = await renderMindmapPngBlob(frame);
            if (navigator.clipboard?.write && window.ClipboardItem) {
                await navigator.clipboard.write([new ClipboardItem({ 'image/png': pngBlob })]);
                addStep(`${label}图片已复制`);
                return;
            }
            await copyText(serializeMindmapSvg(frame), `${label} SVG`);
        } catch (error) {
            addStep(`${label}复制失败：${error.message}`);
        }
    }

    async function saveMindmapImage(frame = mindmapFrame, filenamePrefix = null) {
        try {
            try {
                const pngBlob = await renderMindmapPngBlob(frame);
                downloadBlob(pngBlob, filenamePrefix ? `${filenamePrefix}.png` : defaultFilename('png'), 'image/png');
                addStep('思维导图已保存为 PNG 图片');
            } catch (pngError) {
                const svgText = serializeMindmapSvg(frame);
                downloadBlob(svgText, filenamePrefix ? `${filenamePrefix}.svg` : defaultFilename('svg'), 'image/svg+xml;charset=utf-8');
                addStep(`PNG 导出失败，已保存为 SVG 图片：${pngError.message}`);
            }
        } catch (error) {
            addStep(`思维导图保存失败：${error.message}`);
        }
    }

    function openMindmapFullscreen(source) {
        if (!source || source === 'about:blank') {
            addStep('思维导图尚未生成，无法全屏');
            return;
        }
        fullscreenMindmapFrame.src = `${source}${source.includes('?') ? '&' : '?'}fullscreen=${Date.now()}`;
        mindmapFullscreen.classList.remove('hidden');
        document.body.classList.add('fullscreen-open');
        if (mindmapFullscreen.requestFullscreen) {
            mindmapFullscreen.requestFullscreen().catch(() => {});
        }
    }

    function historyIconId(file) {
        const filename = (file.original_filename || '').toLowerCase();
        const sourceType = file.source_type || '';
        const ext = filename.includes('.') ? filename.split('.').pop() : '';
        if (sourceType === 'wechat') return 'icon-wechat';
        if (sourceType === 'web') return 'icon-globe';
        if (sourceType === 'manual') return 'icon-text';
        if (sourceType === 'long_book') return 'icon-book';
        if (sourceType === 'image') return 'icon-image';
        if (sourceType === 'audio') return 'icon-audio';
        if (sourceType === 'video') return 'icon-video';
        if (ext === 'pdf') return 'icon-pdf';
        if (['docx', 'txt'].includes(ext)) return 'icon-doc';
        if (ext === 'pptx') return 'icon-slides';
        if (['xlsx', 'csv', 'tsv'].includes(ext)) return 'icon-table';
        if (['jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'tif', 'tiff'].includes(ext)) return 'icon-image';
        if (['wav', 'mp3', 'm4a', 'aac', 'flac', 'ogg', 'opus', 'amr'].includes(ext)) return 'icon-audio';
        if (['mp4', 'mov', 'm4v', 'avi', 'mkv', 'webm'].includes(ext)) return 'icon-video';
        return 'icon-folder';
    }

    async function updateFileList() {
        try {
            const response = await fetch('/api/files');
            if (!response.ok) return;
            const files = await response.json();
            fileList.innerHTML = '';
            files.forEach(file => {
                const li = document.createElement('li');
                li.dataset.uid = file.uid;
                li.innerHTML = `<span class="history-file-icon"><svg><use href="#${historyIconId(file)}"></use></svg></span><span class="history-file-name"></span>`;
                li.querySelector('.history-file-name').textContent = file.original_filename;
                li.classList.toggle('active', file.uid === currentUid);
                fileList.appendChild(li);
            });
        } catch (error) {
            console.error('无法更新文件列表:', error);
        }
    }

    function startStreaming(uid) {
        stopCurrentStream();
        currentUid = uid;
        resetProcessPanels();
        showProcessView();
        setRunning('正在创建处理通道...');

        const eventSource = new EventSource(`/stream/${uid}`);
        currentEventSource = eventSource;

        eventSource.onmessage = function(event) {
            const data = JSON.parse(event.data);

            if (data.event === 'step') {
                addStep(data.message);
                setRunning(data.message);
                return;
            }

            if (data.event === 'text_start') {
                setPanelState(textState, '正在流式输出');
                textContent.textContent = '';
                addStep('开始展示提取文本');
                setRunning('正在等待提取文本返回...');
                return;
            }

            if (data.event === 'text') {
                setRunning('正在流式输出提取文本...');
                if (panelC.classList.contains('hidden')) {
                    panelC.classList.remove('hidden');
                    centerActiveOutput(textContent, true);
                }
                textContent.textContent += data.content;
                textContent.scrollTop = textContent.scrollHeight;
                centerActiveOutput(textContent);
                return;
            }

            if (data.event === 'text_end') {
                setPanelState(textState, '提取完成');
                addStep('提取文本完成');
                return;
            }

            if (data.event === 'book_plan') {
                addStep(`章节规划完成：共 ${data.chapters.length} 个章节`);
                setRunning('正在按 Markdown 二级标题生成多张脑图...');
                return;
            }

            if (data.event === 'chapter_start') {
                const panels = createChapterPanels(data.index, data.title, data.chunks);
                panels.textarea.value = '';
                addStep(`开始处理 Markdown 分段 ${data.index}：《${data.title}》`);
                setRunning(`正在输出《${data.title}》Markdown...`);
                centerActiveOutput(panels.textarea, true);
                return;
            }

            if (data.event === 'chapter_text') {
                return;
            }

            if (data.event === 'chapter_text_end') {
                return;
            }

            if (data.event === 'chapter_summary') {
                const panels = createChapterPanels(data.index, `章节 ${data.index}`, 1);
                panels.textarea.value += data.content;
                fitTextareaToContent(panels.textarea);
                panels.textarea.scrollTop = panels.textarea.scrollHeight;
                setRunning(`正在流式输出章节 ${data.index} Markdown...`);
                centerActiveOutput(panels.textarea);
                return;
            }

            if (data.event === 'chapter_summary_end') {
                addStep(`章节 ${data.index} Markdown 生成完成`);
                return;
            }

            if (data.event === 'chapter_mindmap') {
                const panels = createChapterPanels(data.index, data.title, 1);
                panels.mapPanel.classList.remove('hidden');
                panels.iframe.src = `${data.html_url}?t=${Date.now()}`;
                panels.openLink.href = resolveMindmapUrl(data.html_url);
                addStep(`《${data.title}》思维导图生成完成`);
                centerActiveOutput(panels.iframe, true);
                return;
            }

            if (data.event === 'chapter_error') {
                addStep(`章节 ${data.index}《${data.title}》脑图生成失败：${data.message}`);
                setRunning(`章节 ${data.index} 失败，继续处理后续章节...`);
                return;
            }

            if (data.event === 'summary_start') {
                setPanelState(mdState, '正在流式输出');
                mdContent.value = '';
                mdContent.style.height = 'auto';
                addStep('开始展示 Markdown 总结');
                setRunning('正在等待 Markdown 总结返回...');
                return;
            }

            if (data.event === 'summary') {
                setRunning('正在流式输出 Markdown 总结...');
                if (panelD.classList.contains('hidden')) {
                    panelD.classList.remove('hidden');
                    centerActiveOutput(mdContent, true);
                }
                mdContent.value += data.content;
                fitTextareaToContent(mdContent);
                mdContent.scrollTop = mdContent.scrollHeight;
                centerActiveOutput(mdContent);
                return;
            }

            if (data.event === 'summary_end') {
                setPanelState(mdState, '生成完成');
                addStep('Markdown 总结完成');
                return;
            }

            if (data.event === 'end') {
                eventSource.close();
                currentEventSource = null;
                if (data.html_urls) {
                    setMindmapUrls(data.html_urls);
                    addStep('全部章节思维导图生成完成');
                    setPanelCollapsed(panelC, true);
                } else if (data.html_url) {
                    panelE.classList.remove('hidden');
                    centerActiveOutput(mindmapFrame, true);
                    mindmapFrame.src = `${data.html_url}?t=${Date.now()}`;
                    setMindmapUrl(data.html_url);
                    applyMdBtn.disabled = false;
                    addStep('思维导图生成完成');
                    setPanelCollapsed(panelC, true);
                    setPanelCollapsed(panelD, true);
                }
                stopRunning('处理完成');
                updateFileList();
                resetUploadForm();
                return;
            }

            if (data.event === 'error') {
                addStep(`处理失败：${data.message}`);
                stopRunning('处理失败');
                eventSource.close();
                currentEventSource = null;
                resetUploadForm();
            }
        };

        eventSource.onerror = function() {
            addStep('连接中断');
            stopRunning('连接中断');
            eventSource.close();
            currentEventSource = null;
            resetUploadForm();
        };
    }

    async function fetchAndDisplayFileData(uid) {
        stopCurrentStream();
        resetProcessPanels();
        showProcessView('历史脑图');
        addStep('加载历史记录');
        try {
            const response = await fetch(`/get_file_data/${uid}`);
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || '获取文件数据失败');
            currentUid = uid;
            panelC.classList.remove('hidden');
            textContent.textContent = data.text_content;
            if (data.chapters) {
                const links = [];
                data.chapters.forEach(chapter => {
                    const panels = createChapterPanels(chapter.index, chapter.title, 1);
                    panels.textarea.value = chapter.md_content || '';
                    fitTextareaToContent(panels.textarea);
                    panels.mapPanel.classList.remove('hidden');
                    panels.iframe.src = `${chapter.html_path}?t=${Date.now()}`;
                    panels.openLink.href = resolveMindmapUrl(chapter.html_path);
                    links.push({ title: chapter.title, url: chapter.html_path });
                });
                setMindmapUrls(links);
            } else {
                panelD.classList.remove('hidden');
                panelE.classList.remove('hidden');
                mdContent.value = data.md_content;
                fitTextareaToContent(mdContent);
                mindmapFrame.src = `${data.html_path}?t=${Date.now()}`;
                setMindmapUrl(data.html_path);
                applyMdBtn.disabled = false;
            }
            setPanelState(textState, '已加载');
            setPanelState(mdState, '已加载');
            addStep('历史脑图加载完成');
            stopRunning();
        } catch (error) {
            addStep(`加载失败：${error.message}`);
        }
    }

    if (customUploadBtn) {
        customUploadBtn.addEventListener('click', function(event) {
            event.preventDefault();
            fileInput.click();
        });
    }

    function showDefaultHome() {
        renderMode('home');
        showStartView();
    }

    brandHomeBtn.addEventListener('click', showDefaultHome);
    heroHomeBtn.addEventListener('click', showDefaultHome);
    myMapsBtn.addEventListener('click', showHistoryView);
    historyNewTaskBtn.addEventListener('click', showDefaultHome);

    document.querySelectorAll('.nav-item, .nav-pill[data-route="home"]').forEach(button => {
        button.addEventListener('click', () => {
            const kind = button.dataset.kind || 'home';
            renderMode(kind);
            setActiveNav(kind);
            showStartView();
        });
    });

    fileInput.addEventListener('change', function() {
        const mode = inputModes[currentInputMode] || inputModes.home;
        fileName.textContent = fileInput.files.length ? fileInput.files[0].name : mode.fileLabel || '选择文件';
    });

    document.querySelectorAll('.panel-toggle').forEach(button => {
        button.addEventListener('click', () => {
            const panel = document.getElementById(button.dataset.panel);
            setPanelCollapsed(panel, !panel.classList.contains('collapsed'));
        });
    });

    expandAllBtn.addEventListener('click', expandAllPanels);
    newTaskBtn.addEventListener('click', showDefaultHome);

    uploadForm.addEventListener('submit', async (event) => {
        event.preventDefault();
        const mode = inputModes[currentInputMode] || inputModes.home;
        const hasText = manualText.value.trim().length > 0;
        const hasFile = fileInput.files.length > 0;
        if (mode.file && !mode.textarea && !hasFile) {
            setStatus(mode.fileLabel || '请选择文件', true);
            return;
        }
        if (mode.textarea && !mode.file && !hasText) {
            setStatus('请输入或粘贴内容', true);
            return;
        }
        if (!mode.file && !mode.textarea) {
            setStatus('当前模式暂不可用', true);
            return;
        }
        if (!hasText && !hasFile) {
            setStatus('请输入文本或选择文件', true);
            return;
        }

        setStatus('正在创建任务...');
        uploadForm.querySelector('button[type="submit"]').disabled = true;
        document.querySelectorAll('#file-list li').forEach(li => li.classList.remove('active'));
        resetProcessPanels();
        showProcessView();
        addStep('任务已提交');
        setRunning('正在上传并准备处理...');

        try {
            const response = await fetch('/upload', {
                method: 'POST',
                body: new FormData(uploadForm)
            });
            const result = await response.json();
            if (!response.ok) throw new Error(result.error || '上传失败');
            currentUid = result.uid;
            startStreaming(result.uid);
        } catch (error) {
            addStep(`任务创建失败：${error.message}`);
            stopRunning('任务创建失败');
            resetUploadForm();
        }
    });

    fileList.addEventListener('click', (event) => {
        const item = event.target.closest('li[data-uid]');
        if (!item) return;
        const uid = item.dataset.uid;
        document.querySelectorAll('#file-list li').forEach(li => li.classList.remove('active'));
        item.classList.add('active');
        fetchAndDisplayFileData(uid);
    });

    applyMdBtn.addEventListener('click', async () => {
        if (!currentUid) return;
        const markdown = mdContent.value.trim();
        if (!markdown) {
            addStep('Markdown 内容不能为空');
            return;
        }

        applyMdBtn.disabled = true;
        addStep('根据编辑后的 Markdown 更新脑图');
        try {
            const response = await fetch(`/update_mindmap/${currentUid}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ markdown })
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || '更新脑图失败');
            panelE.classList.remove('hidden');
            mdContent.value = data.md_content;
            fitTextareaToContent(mdContent);
            mindmapFrame.src = `${data.html_path}?t=${Date.now()}`;
            setMindmapUrl(data.html_path);
            setPanelState(mdState, '已应用');
            addStep('脑图已更新');
        } catch (error) {
            addStep(`更新失败：${error.message}`);
        } finally {
            applyMdBtn.disabled = false;
        }
    });

    copyTextBtn.addEventListener('click', () => {
        copyText(textContent.textContent, '提取文本');
    });

    saveTextBtn.addEventListener('click', () => {
        downloadBlob(textContent.textContent, defaultFilename('txt'), 'text/plain;charset=utf-8');
        addStep('提取文本已保存为 txt');
    });

    copyMdBtn.addEventListener('click', () => {
        copyText(mdContent.value, 'Markdown 总结');
    });

    saveMdBtn.addEventListener('click', () => {
        downloadBlob(mdContent.value, defaultFilename('md'), 'text/markdown;charset=utf-8');
        addStep('Markdown 总结已保存为 md');
    });

    copyMindmapBtn.addEventListener('click', async () => {
        await copyMindmapImage(mindmapFrame, '思维导图');
    });

    saveMindmapBtn.addEventListener('click', async () => {
        saveMindmapBtn.disabled = true;
        const originalText = saveMindmapBtn.textContent;
        saveMindmapBtn.textContent = '正在保存...';
        try {
            await saveMindmapImage(mindmapFrame);
        } catch (error) {
            addStep(`思维导图保存失败：${error.message}`);
        } finally {
            saveMindmapBtn.disabled = false;
            saveMindmapBtn.textContent = originalText;
        }
    });

    copyLinkBtn.addEventListener('click', () => {
        copyText(currentMindmapUrl, '在线链接');
    });

    renderMode('home');

    fullscreenBtn.addEventListener('click', function() {
        const source = currentMindmapUrl || mindmapFrame.src;
        openMindmapFullscreen(source);
    });

    closeFullscreenBtn.addEventListener('click', () => {
        mindmapFullscreen.classList.add('hidden');
        fullscreenMindmapFrame.src = 'about:blank';
        document.body.classList.remove('fullscreen-open');
        if (document.fullscreenElement) {
            document.exitFullscreen().catch(() => {});
        }
    });

    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && !mindmapFullscreen.classList.contains('hidden')) {
            closeFullscreenBtn.click();
        }
    });

    document.addEventListener('fullscreenchange', () => {
        if (!document.fullscreenElement && !mindmapFullscreen.classList.contains('hidden')) {
            mindmapFullscreen.classList.add('hidden');
            fullscreenMindmapFrame.src = 'about:blank';
            document.body.classList.remove('fullscreen-open');
        }
    });
});
