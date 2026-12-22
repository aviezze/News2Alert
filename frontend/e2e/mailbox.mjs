// Stands in for the mail service in the tests. POST keeps a letter, GET gives all of them back.
import { createServer } from "node:http";

const letters = [];
createServer((request, response) => {
  let body = "";
  request.on("data", (part) => { body += part; });
  request.on("end", () => {
    if (request.method === "POST") letters.push(JSON.parse(body));
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(JSON.stringify(letters));
  });
}).listen(9000);
