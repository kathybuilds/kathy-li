/* Port of src/utils/ga.js; existing page view, refresh and post navigation events. */
(() => {
  // Attach the load listener before the embedded form begins loading.
  document.querySelectorAll('[data-contact-form]').forEach(container => {
    const status = container.querySelector('.contact-status');
    const template = container.querySelector('template');
    const frame = template?.content.querySelector('iframe')?.cloneNode(true);
    if (!status || !frame) return;
    status.hidden = false;
    status.textContent = 'Loading contact form...';
    const timer = window.setTimeout(() => {
      status.textContent = 'The contact form is taking longer than expected. You can open it in a new page below.';
    }, 15000);
    frame.addEventListener('load', () => {
      window.clearTimeout(timer);
      status.hidden = true;
      status.textContent = '';
      frame.hidden = false;
    }, {once:true});
    template.replaceWith(frame);
  });
  // Year archives are ordinary static pages; links remain available without JavaScript.
  document.querySelectorAll('[data-blog-year-filter]').forEach(container => {
    const select = container.querySelector('select');
    if (!select) return;
    select.addEventListener('change', () => window.location.assign(select.value));
    container.hidden = false;
    const fallback = container.parentElement.querySelector('[data-blog-year-links]');
    if (fallback) fallback.hidden = true;
  });
  const isGaEnabled = () => typeof window.gtag === 'function';
  const sendPageView = (path, title) => {
    if (!isGaEnabled()) return;
    window.gtag('event', 'page_view', {page_title:title || document.title,page_location:window.location.href,page_path:path});
  };
  const sendEvent = ({action,category,label,value,...rest}) => {
    if (!isGaEnabled()) return;
    window.gtag('event',action,{event_category:category,event_label:label,...(value===undefined?{}:{value}),...rest});
  };
  sendPageView((window.location.pathname.replace(/\/$/,'') || '/') + window.location.search,document.title);
  document.getElementById('refresh')?.addEventListener('click', () => {
    sendEvent({action:'refresh_click',category:'ui_actions',label:'header_refresh_button'});
    window.location.reload();
  });
  document.querySelectorAll('[data-nav]').forEach(a => a.addEventListener('click', () => {
    if(a.closest('[data-kind="blog"]')) sendEvent({action:'post_navigation',category:'blog_post_navigation',label:a.dataset.nav,destination_slug:a.dataset.slug});
  }));
  document.querySelectorAll('[data-event="contact_form_open"]').forEach(a=>a.addEventListener('click',()=>sendEvent({action:'contact_form_open',category:'ui_actions',label:'contact_form_open'})));
})();
