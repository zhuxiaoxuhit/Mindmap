document.addEventListener('DOMContentLoaded', function() {
    const uploadForm = document.getElementById('upload-form');
    const fileList = document.getElementById('file-list');
    const uploadStatus = document.getElementById('upload-status');
    
    const textContent = document.getElementById('text-content');
    const mdContent = document.getElementById('md-content');
    const mindmapFrame = document.getElementById('mindmap-frame');

    // --- 辅助函数 ---
    function clearStatus() {
        uploadStatus.textContent = '';
        uploadStatus.className = 'status-message';
    }

    function setStatus(message, isError = false) {
        uploadStatus.textContent = message;
        uploadStatus.className = isError ? 'status-message error' : 'status-message success';
    }

    function clearPanels() {
        textContent.textContent = '';
        mdContent.textContent = '';
        mindmapFrame.src = 'about:blank';
    }
    
    function resetUploadForm() {
        uploadForm.reset();
        uploadForm.querySelector('button').disabled = false;
    }

    // --- 【新函数】: 动态更新文件列表 ---
    async function updateFileList() {
        try {
            const response = await fetch('/api/files');
            if (!response.ok) return;
            const files = await response.json();
            
            // 记住当前选中的 uid，以便更新后恢复选中状态
            const activeLi = fileList.querySelector('li.active');
            const activeUid = activeLi ? activeLi.dataset.uid : null;
            
            // 清空现有列表
            fileList.innerHTML = '';
            
            // 重新填充列表
            files.forEach(file => {
                const li = document.createElement('li');
                li.dataset.uid = file.uid;
                li.textContent = file.original_filename;
                // 如果是新上传的文件，或者之前选中的文件，则设为 active
                if (file.uid === activeUid || (files.length > 0 && files[0].uid === file.uid && !activeUid)) {
                     li.classList.add('active');
                }
                fileList.appendChild(li);
            });

        } catch (error) {
            console.error("无法更新文件列表:", error);
        }
    }


    // --- 事件处理 ---

    // 1. 处理文件上传
    uploadForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        
        // 清除上一次的状态和内容
        clearPanels();
        // 取消文件列表中的所有选中状态
        document.querySelectorAll('#file-list li').forEach(li => li.classList.remove('active'));

        setStatus('正在上传并提取文本...');
        uploadForm.querySelector('button').disabled = true;

        const formData = new FormData(uploadForm);
        try {
            const response = await fetch('/upload', {
                method: 'POST',
                body: formData
            });

            const result = await response.json();
            if (!response.ok) {
                throw new Error(result.error || '上传失败');
            }

            textContent.textContent = result.text_content;
            setStatus('文本提取成功，正在请求LLM总结...');
            startStreaming(result.uid);

        } catch (error) {
            setStatus(error.message, true);
            resetUploadForm();
        }
    });

    // 2. 处理流式接收
    function startStreaming(uid) {
        mdContent.textContent = '';
        const eventSource = new EventSource(`/stream/${uid}`);

        eventSource.onmessage = function(event) {
            const data = JSON.parse(event.data);

            if (data.event === 'end') {
                setStatus('总结完成，正在加载思维导图...');
                eventSource.close();
                
                if (data.html_url) {
                    mindmapFrame.src = data.html_url;
                    setStatus('处理完成！', false);
                } else {
                    setStatus('处理完成，但未收到思维导图路径。', true);
                }
                
                // 【核心修改】: 调用新函数更新列表，而不是刷新页面
                updateFileList().then(() => {
                    // 确保新生成的条目被高亮
                    document.querySelectorAll('#file-list li').forEach(li => {
                        li.classList.toggle('active', li.dataset.uid === uid);
                    });
                });
                
                resetUploadForm();

            } else if (data.event === 'error') {
                setStatus(`处理出错: ${data.message}`, true);
                eventSource.close();
                resetUploadForm();

            } else {
                mdContent.textContent += data.content;
                mdContent.scrollTop = mdContent.scrollHeight;
            }
        };

        eventSource.onerror = function() {
            setStatus('与服务器的连接断开', true);
            eventSource.close();
            resetUploadForm();
        };
    }

    // 3. 处理点击文件列表
    fileList.addEventListener('click', (e) => {
        if (e.target.tagName === 'LI') {
            const uid = e.target.dataset.uid;
            
            document.querySelectorAll('#file-list li').forEach(li => li.classList.remove('active'));
            e.target.classList.add('active');

            clearStatus();
            clearPanels();
            fetchAndDisplayFileData(uid);
        }
    });

    // 4. 获取并展示已处理文件的所有数据
    async function fetchAndDisplayFileData(uid) {
        setStatus('正在加载历史记录...');
        try {
            const response = await fetch(`/get_file_data/${uid}`);
            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || '获取文件数据失败');
            }
            textContent.textContent = data.text_content;
            mdContent.textContent = data.md_content;
            mindmapFrame.src = data.html_path;
            setStatus('加载完成。');
        } catch (error) {
            setStatus(error.message, true);
        }
    }
});
