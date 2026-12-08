// nxwright's MCU library for C++: the part for a program on a computer.
//
// A firmware can be compiled for a computer, to run against nxwright's
// simulator in place of a real screen. This header gives that program the
// screen's serial line, over a connection to the simulator:
//
//   nxwright::mcu::SimulatorLine line;
//   if (!line.Open(7000)) {
//     fprintf(stderr, "%s\n", line.error().c_str());
//     return 1;
//   }
//   uint8_t buffer[64];
//   size_t length = nxwright::mcu::SetText(
//       buffer, sizeof buffer, nxwright::screen::home::title, "txt", "Hello");
//   line.Write(buffer, length);
//
// The line carries bytes as they are, the same as a board's serial port. The
// firmware chooses between its board's port and this line when it is
// compiled.
//
// Open finds the simulation in one of two ways, the same two as
// nxwright.mcu.open in Python:
//   - If the environment variable NXWRIGHT_MCU gives an address, such as
//     127.0.0.1:53124, Open connects to that address. The simulator shows
//     its address while its MCU port is Emulator.
//   - Otherwise, if Open is given a port number to listen on, it waits for
//     the simulator to connect to that port of this computer. In the
//     simulator, connect the MCU port over TCP to 127.0.0.1 and that port.
//
// Unlike the core (nxwright_mcu.h), this header uses the C++ standard
// library and the system's sockets, so it is not for a microcontroller.

#ifndef NXWRIGHT_MCU_PC_H_
#define NXWRIGHT_MCU_PC_H_

#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>

#include <string>

#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#ifdef _MSC_VER
#pragma comment(lib, "ws2_32.lib")
#endif
#else
#include <errno.h>
#include <netdb.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <string.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

#include "nxwright_mcu.h"

namespace nxwright {
namespace mcu {

// The environment variable that gives the address of the simulation to
// connect to, written as host:port.
constexpr const char* kAddressVariable = "NXWRIGHT_MCU";

namespace internal {

// What a line's error() gives once the simulation has closed the line. A
// simulation that runs without a debugger ends on an error in the app's
// code, and the program at this end only sees its line close.
constexpr const char* kLineClosed =
    "the simulation closed the line. If an error in the app's code ended the simulation, "
    "`nxwright simulate` printed the error in its terminal.";

#ifdef _WIN32
typedef SOCKET Socket;
constexpr Socket kNoSocket = INVALID_SOCKET;
constexpr int kSendFlags = 0;
inline void CloseSocket(Socket socket) { closesocket(socket); }
inline std::string LastSocketError() {
  return "error " + std::to_string(WSAGetLastError()) + " of the system's sockets";
}
// Windows needs its sockets started once in a program, and stopped at the
// program's end.
inline bool StartSockets() {
  struct Session {
    bool started;
    Session() {
      WSADATA data;
      started = WSAStartup(MAKEWORD(2, 2), &data) == 0;
    }
    ~Session() {
      if (started) WSACleanup();
    }
  };
  static Session session;
  return session.started;
}
inline std::string EnvironmentValue(const char* name) {
  // Asked without a buffer, the system returns the room that the value
  // needs, with its final zero byte, or 0 if the variable is not set.
  const DWORD room = GetEnvironmentVariableA(name, nullptr, 0);
  if (room == 0) return std::string();
  std::string value(room, '\0');
  value.resize(GetEnvironmentVariableA(name, &value[0], room));
  return value;
}
// Whether the last wait ended because a signal arrived. Windows has no
// such signals.
inline bool WaitWasInterrupted() { return false; }
#else
typedef int Socket;
constexpr Socket kNoSocket = -1;
#ifdef MSG_NOSIGNAL
// A send on a connection that the other end closed returns an error. Without
// this flag, the system would end the program with a signal.
constexpr int kSendFlags = MSG_NOSIGNAL;
#else
constexpr int kSendFlags = 0;
#endif
inline void CloseSocket(Socket socket) { close(socket); }
inline std::string LastSocketError() { return strerror(errno); }
// Whether the last wait ended because a signal arrived, and not because of
// the connection.
inline bool WaitWasInterrupted() { return errno == EINTR; }
inline bool StartSockets() { return true; }
inline std::string EnvironmentValue(const char* name) {
  const char* value = getenv(name);
  return value == nullptr ? std::string() : std::string(value);
}
#endif

// Connects to the program that listens at `address`, written as host:port.
// Returns the connection, or kNoSocket, with what went wrong in `reason`.
inline Socket ConnectedTo(const std::string& address, std::string* reason) {
  const size_t colon = address.rfind(':');
  if (colon == std::string::npos) {
    *reason = "it is not a host and a port";
    return kNoSocket;
  }
  if (!StartSockets()) {
    *reason = "the system's sockets did not start";
    return kNoSocket;
  }
  addrinfo hints = addrinfo();
  hints.ai_family = AF_UNSPEC;
  hints.ai_socktype = SOCK_STREAM;
  addrinfo* found = nullptr;
  *reason = "the address was not found";
  if (getaddrinfo(address.substr(0, colon).c_str(), address.substr(colon + 1).c_str(), &hints,
                  &found) != 0) {
    return kNoSocket;
  }
  Socket connected = kNoSocket;
  for (const addrinfo* each = found; each != nullptr && connected == kNoSocket;
       each = each->ai_next) {
    const Socket candidate = socket(each->ai_family, each->ai_socktype, each->ai_protocol);
    if (candidate == kNoSocket) continue;
    if (connect(candidate, each->ai_addr, static_cast<int>(each->ai_addrlen)) == 0) {
      connected = candidate;
    } else {
      *reason = LastSocketError();
      CloseSocket(candidate);
    }
  }
  freeaddrinfo(found);
  return connected;
}

}  // namespace internal

// The screen's serial line, over a connection to nxwright's simulator. A
// SimulatorLine closes its connection when it is destroyed.
class SimulatorLine {
 public:
  SimulatorLine() : socket_(internal::kNoSocket) {}
  ~SimulatorLine() { Close(); }
  SimulatorLine(const SimulatorLine&) = delete;
  SimulatorLine& operator=(const SimulatorLine&) = delete;

  // Opens the line. If the environment variable NXWRIGHT_MCU gives an
  // address, connects to the simulation at that address. Otherwise, if
  // `listen_port` is not 0, waits for the simulator to connect to that port
  // of this computer, on the address 127.0.0.1 alone, so that no other
  // computer can connect. Returns false if it can do neither, and error()
  // then says why.
  bool Open(int listen_port = 0) {
    Close();
    if (!internal::StartSockets()) return Failed("the system's sockets did not start");
    const std::string address = internal::EnvironmentValue(kAddressVariable);
    if (!address.empty()) return Connect(address);
    if (listen_port != 0) return Listen(listen_port);
    return Failed(std::string("no port number to listen on, and the environment variable ") +
                  kAddressVariable + " gives no address of a simulation. Give Open a port " +
                  "number, then connect the simulator's MCU port to it over TCP.");
  }

  bool is_open() const { return socket_ != internal::kNoSocket; }

  // What went wrong in the last call that returned false, or that Read
  // returned -1 for.
  const std::string& error() const { return error_; }

  // Sends the `size` bytes of `data` to the screen. Returns false if the
  // line is not open, or if the simulation closed its end.
  bool Write(const uint8_t* data, size_t size) {
    if (!is_open()) return Failed("the line is not open");
    size_t sent = 0;
    while (sent < size) {
      const int count = static_cast<int>(send(socket_, reinterpret_cast<const char*>(data + sent),
                                              static_cast<int>(size - sent),
                                              internal::kSendFlags));
      if (count <= 0) {
        Close();
        return Failed(internal::kLineClosed);
      }
      sent += static_cast<size_t>(count);
    }
    return true;
  }

  // Reads the bytes that the screen sent into `buffer`, which has room for
  // `size` bytes. Waits for the first byte for `timeout_milliseconds`, or
  // without end if that is negative. Returns how many bytes it read, which
  // is 0 if none came in time. Returns -1 if the line is not open, or once
  // the simulation has closed its end, which happens when the simulation
  // stops.
  int Read(uint8_t* buffer, size_t size, int timeout_milliseconds) {
    if (!is_open()) {
      Failed("the line is not open");
      return -1;
    }
    int ready;
    do {
      fd_set readable;
      FD_ZERO(&readable);
      FD_SET(socket_, &readable);
      timeval wait;
      wait.tv_sec = timeout_milliseconds / 1000;
      wait.tv_usec = (timeout_milliseconds % 1000) * 1000;
      // The first argument is one more than the socket's number. Windows
      // does not use it.
      ready = select(static_cast<int>(socket_) + 1, &readable, nullptr, nullptr,
                     timeout_milliseconds < 0 ? nullptr : &wait);
      // A signal that the program handles ends the wait early. The wait
      // then starts again, with its whole time.
    } while (ready < 0 && internal::WaitWasInterrupted());
    if (ready == 0) return 0;
    const int count = ready < 0 ? -1
                                : static_cast<int>(recv(socket_, reinterpret_cast<char*>(buffer),
                                                        static_cast<int>(size), 0));
    if (count <= 0) {
      Close();
      Failed(internal::kLineClosed);
      return -1;
    }
    return count;
  }

  // Closes the line. Closing a line that is not open does nothing.
  void Close() {
    if (is_open()) internal::CloseSocket(socket_);
    socket_ = internal::kNoSocket;
  }

 private:
  bool Failed(const std::string& reason) {
    error_ = reason;
    return false;
  }

  // Each write goes out at once. By default, the system would keep a short
  // one back to send it with the next.
  void SendAtOnce() {
    const int on = 1;
    setsockopt(socket_, IPPROTO_TCP, TCP_NODELAY, reinterpret_cast<const char*>(&on), sizeof on);
#ifdef SO_NOSIGPIPE
    // On a system without the flag of kSendFlags, this option does the same.
    setsockopt(socket_, SOL_SOCKET, SO_NOSIGPIPE, reinterpret_cast<const char*>(&on), sizeof on);
#endif
  }

  // Connects to the simulation at `address`, written as host:port.
  bool Connect(const std::string& address) {
    std::string reason;
    socket_ = internal::ConnectedTo(address, &reason);
    if (!is_open()) {
      return Failed(std::string("could not connect to the simulation at ") + address +
                    ", the address that " + kAddressVariable + " gives: " + reason);
    }
    SendAtOnce();
    return true;
  }

  // Waits for the simulator to connect to the port `port` of this computer.
  bool Listen(int port) {
    const std::string where = "could not listen on port " + std::to_string(port) + ": ";
    const internal::Socket listening = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (listening == internal::kNoSocket) return Failed(where + internal::LastSocketError());
    sockaddr_in own = sockaddr_in();
    own.sin_family = AF_INET;
    own.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    own.sin_port = htons(static_cast<uint16_t>(port));
    if (bind(listening, reinterpret_cast<const sockaddr*>(&own), sizeof own) != 0 ||
        listen(listening, 1) != 0) {
      const std::string reason = internal::LastSocketError();
      internal::CloseSocket(listening);
      return Failed(where + reason);
    }
    socket_ = accept(listening, nullptr, nullptr);
    const std::string reason = internal::LastSocketError();
    internal::CloseSocket(listening);
    if (!is_open()) return Failed(where + reason);
    SendAtOnce();
    return true;
  }

  internal::Socket socket_;
  std::string error_;
};

}  // namespace mcu
}  // namespace nxwright

#endif  // NXWRIGHT_MCU_PC_H_
