(async () => {
  const config = {
    startOnLoad: false, securityLevel: 'strict', suppressErrorRendering: true, theme: 'dark',
    htmlLabels: false, flowchart: {htmlLabels: false},
    secure: ['securityLevel','secure','startOnLoad','theme','themeVariables','htmlLabels','flowchart','maxTextSize','suppressErrorRendering'],
    themeVariables: {
      darkMode: true, background: '#16191b', primaryColor: '#24342e', primaryTextColor: '#eff5f1',
      primaryBorderColor: '#87b7a3', lineColor: '#c9d5cf', secondaryColor: '#27303a', tertiaryColor: '#222728'
    }
  };
  const api = window.mermaid;
  if (!api) return;
  api.initialize(config);
  let seq = 0;
  for (const figure of document.querySelectorAll('figure.diagram')) {
    const details = figure.querySelector('details');
    const source = details.querySelector('code').textContent;
    const view = figure.querySelector('.diagram-view');
    try {
      const {svg} = await api.render('wikiDiagram' + (++seq), source);
      view.innerHTML = svg;
      details.open = false;
    } catch {
      view.textContent = '図を描画できませんでした。ソースを表示しています。';
      details.open = true;
    }
  }
})();