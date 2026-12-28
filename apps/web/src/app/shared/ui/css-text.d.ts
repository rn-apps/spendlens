/** A stylesheet imported `with { loader: 'text' }`, as the colour specs do. */
declare module '*.css' {
  const text: string;
  export default text;
}
