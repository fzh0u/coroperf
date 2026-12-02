// Current-source reconstruction of NVIDIA/stdexec#1909, not the original build.
// Uses the unmodified upstream impulse_scheduler in place of the unpublished
// MainThreadScheduler. Boost.Asio 1.90.0 replaces the unspecified Asio version.
#include <stdexec/execution.hpp>
#include <exec/task.hpp>
#include <exec/asio/use_sender.hpp>
#include <test_common/schedulers.hpp>
#include <boost/asio.hpp>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <string_view>
#include <thread>
#include <sys/syscall.h>
#include <unistd.h>

namespace asio = boost::asio;
std::mutex output_mutex;

extern "C" __attribute__((noinline))
void observation(const char *event, const void *object, long value)
{
  const auto now = std::chrono::steady_clock::now().time_since_epoch();
  std::lock_guard lock(output_mutex);
  std::printf("{\"event\":\"%s\",\"object\":\"%p\",\"value\":%ld,\"tid\":%ld,\"timestamp_ns\":%lld}\n",
              event, object, value, syscall(SYS_gettid),
              static_cast<long long>(std::chrono::duration_cast<std::chrono::nanoseconds>(now).count()));
  std::fflush(stdout);
}

enum class Form { reschedule, starts_on, future, starts_on_reschedule };

exec::task<void> run_timer(asio::io_context &io)
{
  observation("timer_task_enter", __builtin_coro_frame(), 0);
  asio::steady_timer timer(io);
  timer.expires_after(std::chrono::seconds(10));
  observation("timer_wait_enter", &timer, 0);
  auto [ec] = co_await timer.async_wait(asio::as_tuple(exec::asio::use_sender));
  observation("timer_wait_return", &timer, ec.value());
  observation("timer_task_return", __builtin_coro_frame(), 0);
}

exec::task<void> run_associated(stdexec::counting_scope &scope, asio::io_context &io, Form form)
{
  observation("associated_task_enter", __builtin_coro_frame(), static_cast<long>(form));
  if (form == Form::reschedule)
  {
    co_await exec::reschedule_coroutine_on(stdexec::inline_scheduler{});
    co_await stdexec::associate(run_timer(io), scope.get_token());
  }
  else if (form == Form::future)
  {
    co_await stdexec::spawn_future(run_timer(io), scope.get_token(),
                                 stdexec::prop(stdexec::get_start_scheduler, stdexec::inline_scheduler{}));
  }
  else
  {
    if (form == Form::starts_on_reschedule)
      co_await exec::reschedule_coroutine_on(stdexec::inline_scheduler{});
    co_await stdexec::starts_on(stdexec::inline_scheduler{},
                               stdexec::associate(run_timer(io), scope.get_token()));
  }
  observation("associated_task_return", __builtin_coro_frame(), static_cast<long>(form));
}

exec::task<void> run_chain(stdexec::counting_scope &scope, asio::io_context &io, Form form)
{
  observation("chain_task_enter", __builtin_coro_frame(), static_cast<long>(form));
  co_await run_associated(scope, io, form);
  observation("chain_task_return", __builtin_coro_frame(), static_cast<long>(form));
}

struct Terminal
{
  using receiver_concept = stdexec::receiver_tag;
  std::atomic<bool> &done;
  void set_value() && noexcept { observation("root_value", &done, 0); done = true; }
  void set_stopped() && noexcept { observation("root_stopped", &done, 0); done = true; }
  void set_error(std::exception_ptr) && noexcept { observation("root_error", &done, 0); std::abort(); }
  auto get_env() const noexcept { return stdexec::empty_env{}; }
};

int main(int argc, char **argv)
{
  if (argc != 2) return 2;
  Form form;
  const std::string_view argument(argv[1]);
  if (argument == "reschedule") form = Form::reschedule;
  else if (argument == "starts-on") form = Form::starts_on;
  else if (argument == "future") form = Form::future;
  else if (argument == "starts-on-reschedule") form = Form::starts_on_reschedule;
  else return 2;

  asio::io_context io;
  auto guard = asio::make_work_guard(io);
  impulse_scheduler scheduler;
  stdexec::counting_scope scope;
  std::atomic<bool> terminal = false;
  std::thread io_thread([&] { io.run(); observation("io_run_return", &io, 0); });
  auto op = stdexec::connect(stdexec::starts_on(scheduler, run_chain(scope, io, form)), Terminal{terminal});
  stdexec::start(op);
  if (!scheduler.try_start_next()) std::abort();
  observation("initial_pump_return", &scope, 0);

  std::mutex join_mutex;
  std::condition_variable join_cv;
  bool joined = false;
  std::thread join_thread([&]
  {
    observation("scope_join_enter", &scope, 0);
    stdexec::sync_wait(scope.join());
    observation("scope_join_return", &scope, 0);
    { std::lock_guard lock(join_mutex); joined = true; }
    join_cv.notify_all();
  });
  guard.reset();
  observation("scope_stop_enter", &scope, 0);
  scope.request_stop();
  observation("scope_stop_return", &scope, 0);
  io_thread.join();
  observation("io_join_return", &scope, 0);

  bool joined_before_pump;
  {
    std::unique_lock lock(join_mutex);
    joined_before_pump = join_cv.wait_for(lock, std::chrono::seconds(1), [&] { return joined; });
  }
  auto data = scheduler.schedule().data_;
  long pending;
  { std::lock_guard lock(data->mutex_); pending = data->all_commands_.size(); }
  observation("scope_join_before_cleanup", &scope, joined_before_pump);
  observation("scheduler_pending_before_cleanup", data.get(), pending);
  observation("root_done_before_cleanup", &terminal, terminal.load());

  // Drain the scheduler only after the observation window. This is also bounded
  // cleanup for the stalled branch; the scope is always joined before destruction.
  observation("cleanup_pump_enter", data.get(), 0);
  unsigned commands = 0;
  while (scheduler.try_start_next())
    if (++commands > 64) std::abort();
  observation("cleanup_pump_return", data.get(), commands);
  join_thread.join();
  observation("root_done_after_cleanup", &terminal, terminal.load());
  return terminal.load() && joined ? 0 : 1;
}
