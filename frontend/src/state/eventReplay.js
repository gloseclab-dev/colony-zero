export async function replayEventsAfter(store, fetchPage, startingSequence, { pageSize = 500, maxPages = 5 } = {}) {
  let cursor = startingSequence;
  let received = 0;
  for (let pageNumber = 0; pageNumber < maxPages; pageNumber += 1) {
    const page = await fetchPage(cursor);
    if (!Array.isArray(page) || page.length === 0) break;
    const orderedPage = [...page].filter((event) => Number.isInteger(event?.sequence))
      .sort((left, right) => left.sequence - right.sequence);
    for (const event of orderedPage) store.ingestEvent(event);
    received += page.length;
    const next = orderedPage.at(-1)?.sequence;
    if (!Number.isInteger(next) || next <= cursor) break;
    cursor = next;
    if (page.length < pageSize) break;
  }
  return { cursor, received };
}
