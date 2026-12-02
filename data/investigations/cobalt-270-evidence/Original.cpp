#include <boost/cobalt.hpp>
  #include <boost/cobalt/io.hpp>
  #include <iostream>

  using namespace boost;
  
  cobalt::main co_main(int, char *[]) {
  
      std::cout << "Starting co_main\n";
  
      cobalt::io::acceptor acceptor(cobalt::io::endpoint{cobalt::io::tcp_v4, "0.0.0.0", 55555});
      auto [ec, sock] = co_await as_tuple(acceptor.accept());
      if (ec) {
          std::cout << "Error: " << ec.what() << std::endl;
      } else {
          std::cout << "Socket accepted\n";
      }
  
      co_return 0;
  }
