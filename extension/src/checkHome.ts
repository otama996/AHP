// Runs only in the isolated main frame after the user presses the check button.
// Keep self-contained: Chrome serializes this function without module bindings.
export function checkHome(){
  if (location.origin !== 'https://chatgpt.com' || location.pathname !== '/') return null
  const visible = (selector:string) => {
    for (const node of document.querySelectorAll(selector)) {
      if (node.getClientRects().length > 0 && getComputedStyle(node).visibility === 'visible') return true
    }
    return false
  }
  return {
    login:visible('[data-testid="login-button"],[data-testid="mobile-login-button"],[aria-label="Log in"],[aria-label="登录"],#mobile-auth-title'),
    profile:visible('[data-testid="profile-button"],[data-testid="accounts-profile-button"],[aria-label="Open profile menu"],[aria-label^="打开个人资料菜单"],[data-testid="accounts-profile-button"] button,[data-testid="profile-menu-button"],[data-testid="sidebar-profile-button"],[aria-label="打开个人资料菜单"]'),
    search:visible('[data-testid="search-chats-button"],[data-testid="search-button"],nav [aria-label*="搜索"],nav [aria-label*="Search"],a[href="/search"],[data-testid="history-search-button"]'),
    history:visible('nav a[href^="/c/"],aside a[href^="/c/"],[data-testid="history-item"] a[href^="/c/"]')
  }
}

