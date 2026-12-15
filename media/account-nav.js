const accountLinks = document.querySelector('.account-links');
window.addEventListener('pageshow', async () => {
  try {
    const response = await fetch('/account/status', {cache: 'no-store'});
    if (!response.ok) return;
    const {signedIn} = await response.json();
    for (const link of accountLinks.querySelectorAll('a')) {
      link.hidden = link.pathname === '/account/' ? !signedIn : signedIn;
    }
  } catch {
    // Both public account links still work when the status request is unavailable.
  }
});
