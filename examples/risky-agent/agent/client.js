async function fetchWithRetry(url) {
  while (true) {
    try {
      return await fetch(url);
    } catch (err) {
      await new Promise((resolve) => setTimeout(resolve, 1000));
    }
  }
}
module.exports = { fetchWithRetry };
