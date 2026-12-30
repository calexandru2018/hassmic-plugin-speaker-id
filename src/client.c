/* Build the pinned client here so enrollment can use its synchronous write.
 * hm_store_put() queues BUSY for retry and hm_store_get() reads that queue.
 * Neither a queued candidate nor an older pending save may replace the winner
 * later. Keep the older save on failure, supersede it only after an ACK. */
#include "hmplugin.c"

int store_confirmed(const char *key, const void *data, size_t len, int *why)
{
    if (stopped_now(why) || store_put_now(key, data, len, why) != 0) return -1;
    for (int i = 0; i < npend; i++)
        if (!strcmp(pend[i].key, key)) { pend_drop(i); break; }
    return 0;
}
