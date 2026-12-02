#include <filesystem>
#include <string>
#include <boost/asio/thread_pool.hpp>
#include <boost/asio/awaitable.hpp>
#include <boost/asio/use_awaitable.hpp>
#include <boost/asio/co_spawn.hpp>
#include <boost/asio/detached.hpp>
#include <boost/asio/this_coro.hpp>
#include <boost/asio/as_tuple.hpp>
#include <boost/asio/experimental/awaitable_operators.hpp>
#include <boost/asio/experimental/concurrent_channel.hpp>

#include <syncstream>
#include <iostream>

boost::asio::awaitable<void> send_to_channel(
	boost::asio::experimental::concurrent_channel<void()>& ch)
{
	co_await boost::asio::this_coro::throw_if_cancelled(false);

	std::osyncstream(std::cerr) << "Sending to channel...\n";
	auto [ec] = co_await ch.async_send(boost::asio::as_tuple(boost::asio::use_awaitable));
	std::osyncstream(std::cerr) << "Error " << ec << "\n";
}

int main(int argc, char **argv)
{
	boost::asio::thread_pool ctx{ 20 };

	boost::asio::experimental::concurrent_channel<void()> ch(ctx);

	using namespace boost::asio::experimental::awaitable_operators;
	for (int i = 0; i < 50; ++i)
	{
		boost::asio::co_spawn(ctx, send_to_channel(ch),
			boost::asio::detached);
	}

	while (!std::filesystem::exists(std::string(argv[1]) + ".close"))
		std::this_thread::sleep_for(std::chrono::milliseconds(1));
	std::cerr << "Closing channel!\n";

        // I would expect this call to cancel all outstanding async
        // operations, but this does not happen.
	ch.close();
	while (!std::filesystem::exists(std::string(argv[1]) + ".cancel"))
		std::this_thread::sleep_for(std::chrono::milliseconds(1));
	ch.cancel();

	ctx.join();
}
