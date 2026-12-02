import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Job
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch

private inline fun <T : AutoCloseable, R> T.useReportingCleanupFailure(block: (T) -> R): R {
    var bodyFailure: Throwable? = null
    try {
        return block(this)
    } catch (failure: Throwable) {
        bodyFailure = failure
        throw failure
    } finally {
        try {
            close()
        } catch (cleanup: Throwable) {
            val prior = bodyFailure
            if (prior == null || (prior is CancellationException && cleanup !is CancellationException)) {
                throw cleanup
            }
            if (prior !== cleanup) {
                prior.addSuppressed(cleanup)
            }
        }
    }
}

private class Resource(private val closeFailure: Throwable?) : AutoCloseable {
    var closeCalls = 0
        private set

    override fun close() {
        ++closeCalls
        closeFailure?.let { throw it }
    }
}

private fun identity(obj: Any?): Int = if (obj == null) 0 else System.identityHashCode(obj)

private fun outcome(mode: String, view: String, error: Throwable?, job: Job? = null) {
    val fields = listOf(
        mode, view, identity(job), identity(error), error?.javaClass?.simpleName ?: "-",
        error?.suppressedExceptions?.joinToString(",") { identity(it).toString() } ?: "",
    )
    println(fields.joinToString("|"))
}

private suspend fun verify(
    mode: String,
    reportCleanup: Boolean,
    closeFailure: Throwable?,
    ordinaryBodyFailure: Throwable? = null,
) {
    val resource = Resource(closeFailure)
    val registered = CompletableDeferred<Unit>()
    val allowBodyFailure = CompletableDeferred<Unit>()
    val childFinished = CompletableDeferred<Throwable?>()
    var boundaryFailure: Throwable? = null
    val body: suspend () -> Unit = {
        registered.complete(Unit)
        if (ordinaryBodyFailure == null) {
            awaitCancellation()
        } else {
            allowBodyFailure.await()
            throw ordinaryBodyFailure
        }
    }

    outcome(mode, "expected-close", closeFailure)
    try {
        coroutineScope {
            val child = launch {
                if (reportCleanup) {
                    resource.useReportingCleanupFailure { body() }
                } else {
                    resource.use { body() }
                }
            }
            child.invokeOnCompletion { error ->
                outcome(mode, "child-completion", error, child)
                childFinished.complete(error)
            }
            registered.await()
            if (ordinaryBodyFailure == null) {
                child.cancelAndJoin()
            } else {
                allowBodyFailure.complete(Unit)
                child.join()
            }
        }
    } catch (failure: Throwable) {
        boundaryFailure = failure
    }
    outcome(mode, "scope-result", boundaryFailure)
    val childFailure = childFinished.await()
    check(resource.closeCalls == 1)
    when {
        ordinaryBodyFailure != null -> {
            check(childFailure === ordinaryBodyFailure && boundaryFailure === ordinaryBodyFailure)
            check(ordinaryBodyFailure.suppressedExceptions.single() === closeFailure)
        }
        reportCleanup && closeFailure != null && closeFailure !is CancellationException -> {
            check(childFailure === closeFailure && boundaryFailure === closeFailure)
        }
        else -> {
            check(childFailure is CancellationException && boundaryFailure == null)
            check(childFailure.suppressedExceptions.singleOrNull() === closeFailure)
        }
    }
}

suspend fun main() {
    verify("stock-use", false, IllegalStateException("close failed"))
    verify("reported-cleanup", true, IllegalStateException("close failed"))
    verify("plain-cancellation", true, null)
    verify("body-failure", true, IllegalStateException("close failed"), IllegalArgumentException("body failed"))
    verify("cancelling-close", true, CancellationException("close cancelled"))
}
