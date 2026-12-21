(function() {
  if (document.getElementById('ez-chat-widget')) return;

  const style = document.createElement('style');
  style.innerHTML = `
    #ez-chat-toggle {
      position: fixed;
      bottom: 20px;
      right: 20px;
      width: 56px;
      height: 56px;
      background: #4A90E2;
      border-radius: 50%;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      box-shadow: 0 4px 12px rgba(0,0,0,0.2);
      z-index: 9999;
      font-size: 24px;
    }
    #ez-chat-widget {
      position: fixed;
      bottom: 90px;
      right: 20px;
      width: 380px;
      height: 600px;
      border: none;
      border-radius: 12px;
      box-shadow: 0 4px 20px rgba(0,0,0,0.2);
      z-index: 9998;
      display: none;
    }
    #ez-chat-modal-overlay {
      position: fixed;
      top: 0; left: 0;
      width: 100vw;
      height: 100vh;
      background: rgba(0,0,0,0.5);
      display: none;
      align-items: center;
      justify-content: center;
      z-index: 99999;
    }
    #ez-chat-modal-overlay.active {
      display: flex;
    }
    #ez-chat-modal {
      background: #fff;
      border-radius: 12px;
      width: 90vw;
      max-width: 900px;
      height: 80vh;
      display: flex;
      flex-direction: column;
      overflow: hidden;
      box-shadow: 0 8px 32px rgba(0,0,0,0.3);
    }
    #ez-chat-modal-header {
      padding: 16px 20px;
      background: #4A90E2;
      color: white;
      font-weight: bold;
      font-size: 16px;
      font-family: sans-serif;
    }
    #ez-chat-modal-body {
      flex: 1;
      overflow: hidden;
    }
    #ez-chat-modal-body iframe {
      width: 100%;
      height: 100%;
      border: none;
    }
    #ez-chat-modal-footer {
      padding: 12px 20px;
      border-top: 1px solid #ddd;
      display: flex;
      justify-content: flex-end;
    }
    #ez-chat-modal-close {
      padding: 6px 16px;
      background: #fff;
      color: #222;
      border: 1px solid #c3c8ce;
      border-bottom-color: #9fa6ae;
      border-radius: 3px;
      box-shadow: 0 1px 2px rgba(0,0,0,.14), inset 0 1px 0 #fff;
      cursor: pointer;
      font-size: 14px;
      font-family: sans-serif;
    }
  `;
  document.head.appendChild(style);

  // 토글 버튼
  const toggle = document.createElement('div');
  toggle.id = 'ez-chat-toggle';
  toggle.innerHTML = '💬';
  document.body.appendChild(toggle);

  // 챗봇 iframe
  const iframe = document.createElement('iframe');
  iframe.id = 'ez-chat-widget';
  iframe.src = 'http://localhost:5173';
  document.body.appendChild(iframe);

  // 모달 오버레이
  const overlay = document.createElement('div');
  overlay.id = 'ez-chat-modal-overlay';

  const modal = document.createElement('div');
  modal.id = 'ez-chat-modal';

  const modalHeader = document.createElement('div');
  modalHeader.id = 'ez-chat-modal-header';

  const modalBody = document.createElement('div');
  modalBody.id = 'ez-chat-modal-body';

  const modalFooter = document.createElement('div');
  modalFooter.id = 'ez-chat-modal-footer';

  const closeBtn = document.createElement('button');
  closeBtn.id = 'ez-chat-modal-close';
  closeBtn.innerHTML = '닫기';
  closeBtn.onclick = () => {
    overlay.classList.remove('active')
    modalBody.innerHTML = ''
  }

  modalFooter.appendChild(closeBtn)
  modal.appendChild(modalHeader)
  modal.appendChild(modalBody)
  modal.appendChild(modalFooter)
  overlay.appendChild(modal)
  document.body.appendChild(overlay)

  // iframe에서 모달 열기 메시지 수신
  let pendingModalData = null

  window.addEventListener('message', (event) => {
    if (event.data && event.data.type === 'OPEN_MODAL') {
      modalHeader.innerHTML = event.data.title

      pendingModalData = {
        type: 'MODAL_DATA',
        chart_type: event.data.chart_type,
        lot_no: event.data.lot_no || null,
        data: event.data.data || []
      }

      const modalIframe = document.createElement('iframe')
      modalIframe.style.cssText = 'width:100%;height:100%;border:none;'
      modalBody.innerHTML = ''
      modalBody.appendChild(modalIframe)
      overlay.classList.add('active')
      modalIframe.src = 'http://localhost:5173/modal'
    }

    // ModalPage가 준비됐다고 알리면 데이터 전달
    if (event.data && event.data.type === 'MODAL_READY') {
      const modalIframe = modalBody.querySelector('iframe')
      if (modalIframe && pendingModalData) {
        modalIframe.contentWindow.postMessage(pendingModalData, '*')
        pendingModalData = null
      }
    }
  })

  // 토글
  let isOpen = false;
  toggle.addEventListener('click', function() {
    isOpen = !isOpen;
    iframe.style.display = isOpen ? 'block' : 'none';
    toggle.innerHTML = isOpen ? '✕' : '💬';
  });
})();