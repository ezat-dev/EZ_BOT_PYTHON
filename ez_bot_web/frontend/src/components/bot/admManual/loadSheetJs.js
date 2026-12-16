/* SheetJS(xlsx.full.min.js)를 필요할 때 한 번만 불러온다.
   ez_bot이 쓰던 파일(resources/js/sheetjs/xlsx.full.min.js)을 public/vendor/sheetjs/에 그대로 두었다 —
   npm 의존성을 늘리지 않고, 엑셀 미리보기를 열 때만 내려받게 한다. 로드되면 window.XLSX가 생긴다. */

let loading = null;

export default function loadSheetJs() {
  if (window.XLSX) return Promise.resolve(window.XLSX);
  if (!loading) {
    loading = new Promise((resolve, reject) => {
      const s = document.createElement('script');
      s.src = `${import.meta.env.BASE_URL}vendor/sheetjs/xlsx.full.min.js`;
      s.async = true;
      s.onload = () => (window.XLSX ? resolve(window.XLSX) : reject(new Error('SheetJS 로드 실패')));
      s.onerror = () => {
        loading = null;
        s.remove();
        reject(new Error('SheetJS 로드 실패'));
      };
      document.head.appendChild(s);
    });
  }
  return loading;
}
