importScripts('{% static "js/jsQR.min.js" %}');
self.onmessage = function (e) {
    const { imageData, width, height } = e.data;
    const code = jsQR(imageData, width, height); // 在 Worker 中解碼 QR Code
    if (code) {
        self.postMessage({ qrData: code.data }); // 將結果發回主線程
    } else {
        self.postMessage({ qrData: null }); // 未檢測到 QR Code
    }
};