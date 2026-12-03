// Google Analytics as on the Furo-era docs: page views under /docs on harp-project.net, harp-prefixed cookies.
window.dataLayer = window.dataLayer || []

function gtag() {
  dataLayer.push(arguments)
}

gtag("js", new Date())

gtag("config", "G-N70DVZ38R7", {
  page_path: "/docs" + window.location.pathname,
  cookie_domain: "harp-project.net",
  cookie_prefix: "harp",
})
