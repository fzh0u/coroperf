import kotlin.coroutines.Continuation
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine

@JsName("coroPerfKotlinEvent")
external fun observe(name: String, failure: Throwable?)

suspend fun main() {
    val mode = js("process.env.KOTLIN_ENTRY_CASE") as String
    val waiting = CompletableDeferred<Continuation<Unit>>()
    CoroutineScope(SupervisorJob()).launch {
        val target = waiting.await()
        val failure = if (mode == "success") null else IllegalStateException("suspend-main-entry-regression")
        observe("submitted", failure)
        try {
            if (failure == null) target.resume(Unit) else target.resumeWithException(failure)
            observe("resumer_returned", failure)
        } catch (caught: Throwable) {
            observe("resumer_caught", caught)
        }
    }
    try {
        suspendCancellableCoroutine<Unit> { waiting.complete(it) }
        observe("main_success", null)
    } catch (caught: Throwable) {
        if (mode != "handled") throw caught
        observe("main_handled", caught)
    }
}
