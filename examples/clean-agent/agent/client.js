async function fetchWithRetry(url) {
  let delay = 500;
  for (let attempt = 0; attempt < 5; attempt++) {
    try {
      return await fetch(url);
    } catch (err) {
      if (attempt === 4) throw err;
      await new Promise((resolve) => setTimeout(resolve, delay + Math.random() * 200));
      delay *= 2;
    }
  }
}
module.exports = { fetchWithRetry };
