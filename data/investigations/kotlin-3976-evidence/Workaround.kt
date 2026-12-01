import kotlinx.coroutines.*
import kotlin.coroutines.Continuation
import kotlin.coroutines.EmptyCoroutineContext
import kotlin.coroutines.resumeWithException
import kotlin.coroutines.startCoroutine

val mainContinuation = CompletableDeferred<Continuation<Unit>>()
val scope = CoroutineScope(EmptyCoroutineContext)

suspend fun runMain() {

    // Wait for the main coroutine to suspend and resume it exceptionally
    scope.launch {
        val continuation = mainContinuation.await()
        val exception = Exception("Test exception")
        try {
            continuation.resumeWithException(exception)
        } catch (unexpected: Throwable) {
            // This should get printed
            println("Unexpected exception: $unexpected")
        }
    }

    // Suspend the main coroutine 
    suspendCancellableCoroutine {
        mainContinuation.complete(it)
    }

}

// Node/browser application workaround; not a compiler or library repair.
private external fun setTimeout(callback: () -> Unit, delay: Int): dynamic

fun main() {
    val body: suspend () -> Unit = { runMain() }
    body.startCoroutine(object : Continuation<Unit> {
        override val context = EmptyCoroutineContext
        override fun resumeWith(result: Result<Unit>) {
            result.exceptionOrNull()?.let { failure ->
                setTimeout({ throw failure }, 0)
            }
        }
    })
}
