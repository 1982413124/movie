import Image from "next/image";

export default function MovieSummary({ selectedScreening: show, availableSeats, movie }) {
  return (
    <header className="seat-summary">
      {movie.poster_image && <Image src={movie.poster_image} unoptimized alt="" width={50} height={75} />}
      <div>
        <h1>{movie.title}</h1>
        <p>{show.dateLabel}</p>
        <strong>{show.startTime} ～ {show.endDayOffset ? "翌" : ""}{show.endTime}</strong>
        <p>{show.screenName}　残り{availableSeats}席{movie.age_rating && "　" + movie.age_rating}</p>
      </div>
    </header>
  );
}
