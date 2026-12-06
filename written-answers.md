## 1. A service stores user names in users.display_name. A proposed release introduces users full_name, changes all application reads and writes to the new column, and drops display_name in the same deployment. The service uses rolling deployment, so old and new application instances run concurrently. The release must also support rollback. Explain why this release can fail and propose a safe sequence of database and application changes.

If we delete "display_name" and read only from "full_name" first, read requests in the new instances to old values will fail because there is no "full_name" available in the old values before we complete the backfill, and read requests in the old instances will also fail because we have delete "display_name" from the database and there isn't any "display_name" field to read from old values as well.

We should implment dual read and dual write solutions. First we add the new column of "full_name" to the database that is nullable, and the service still read "display_name" from the database. Then, we do dual write to both of the fields of "display_name" and "full_name" in the every new write request. The next step is to do the backfill of all of the existing rows for the new field "full_name" using the value in field "display_name". After the backfill is done, we guarantee that all of the old rows have "full_name" and all of the new items that are being added also have "full_name" as we do dual write. Lastly, we can start dual read, making sure every read request reads from "full_name", and fall back to reading from "display_name", and record the fallback rate metric. After a while of doing dual read and we make sure the fall back rate is stable to 0 percent, we can only read from the new field of "full_name", and also stop dual write to only write to "full_name". Finally, we can delete the old field "diaplay_name" completely from the database.

## 2. Certificate details are cached for 60 seconds. Request A misses the cache and reads ACTIVE from the database. Before A writes to the cache, request B revokes the certificate, commits the database transaction, and deletes the cache entry. A then writes its stale ACTIVE value into the cache. A colleague proposes reducing the cache TTL to five seconds. Explain why this does not fix the problem. Redesign the read and revocation paths so that any read starting after B returns success cannot receive the stale ACTIVE value.

Changing the TTL to 5 seconds does not help at all, because the problem happens between a cache miss and the new cache write. Even if the TTL is 5 seconds, after the cache expires, A could still hit a cache miss and read ACTIVE from the database, and if B revokes the certificate right before A writes back to the cache and after A reads from the database, this issue will still remain. Essentially, cache TTL has nothing to do with this issue.

We can fix this issue by having a version number of the certificate in the database, and couple a write-back to cache with the actual write to the database in the same request. Every time we do update the database in a request, we also write the updated value to the cache in the same request with the updated version as well. And when we write to the cache, we always check the version number. If the version number of the new value is less than the version number of the existing value, we abandon this cache update.

So here what will happen is

1. A hits the cache miss
2. A reads from the database with the old ACTIVE value with a version number of 7
3. B writes the new REVOKE value to the database, updates the version number to 8
4. B updates the cache with REVOKE value along with version number 8
5. A updates the cache with ACTIVE value along with version number 7, since there is already a cache with version number 8, and 7 is less than 8, we do not execute this cache update. The value in the cache will remain to the REVOKE value with version number 8
6. If A updates the cache first before B updates it, it is also fine, because B's update will successfully update the cache to the right latest value of REVOKE along with version number of 8, as 8 is larger than 7.
7. When a new request C reads after B finishes, we can always make sure C reads REVOKE in version 8 from the cache, because B makes sure the consistency between the database and the cache as always.

## 3. Service A has 50 request workers. Every request to its /report endpoint calls Service B with a 100 ms timeout and up to three retries. Traffic to /report remains at 1,000 requests per second. B's latency suddenly rises from 20 ms to 2 seconds, and unrelated endpoints on A soon stop responding. Explain the chain of failure, including the effect of retries. Redesign /report so unrelated endpoints remain available, and state what /report should return when B is unhealthy.

Prviously, we have 1000 requests per second with 20ms of latency for each, so we need about 1000 requests / second \* 0.02 second = 20 requests to handle every second, which is manageable with our 50 workers.

Now the latency has rised to 2 seconds, and we have a timeout of 100ms in 3 retires, so every request would time out while still taking 100 ms _ (3 + 1) = 400 ms minimal without considering the time between retires and overhead. Then we need at least 1000 requests / second _ 0.4 second = 400 requests to handle every second, way over our 50 workers working at the same time.

Then the queue for workers to pick up will increase second after second, making a huge dropping rate of successful requests. And requests to other endpoints which also need these workers won't get resources to run as well.

And most of all of the retries are unnecessary in this scenario because we know service B is having issue at the moment.

We should

1. Allocate separate workers to /report only, so Service B itself won't need to compete with other endpoint, or vice versa. It is easier to plan scaling based on the endpoint, and eliminate the resource dependencies between endpoints.
2. We should have a circuit breaker for calling service B. We can have metrics of service B's timeout rate and failure rate. If these metrics increases drastically in a short time, we should enable the circuit breaker to prevent most of the calls to service B directly. And we only remove the circuit breaker if the limited requests to service B recovers on these metrics.
3. We should redesign the retry mechanism to rely on the response and circuit breaker status. If the circuit breaker is on, we should never retry until the metrics recover and the circuit breaker is off again to save time and resources.
4. We could also deploy autoscaling rules to the workers for /report as well, so we can handle more severe situations better. Even if every request to service B is still under the retry limit of 100 ms, but if every one of them rises to 90 ms, it will still exceed the 50 workers that we have. Autoscaling can manage this situation better.

Lastly, when service B is unhealthy, we can return

1. 504 Gateway Timeout - when we get timeout from service B
2. 502 Bad Gateway - when we get invalid requests from service B
3. 503 Service Unavailable - when the circuit breaker in on on service B
